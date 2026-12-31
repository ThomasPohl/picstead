import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { ApiError, type Position, api } from "./api";
import mapUrl from "./data/map.json?url";
import { useEdits } from "./edits-hook";
import { count, errorText, number } from "./format";
import { PACK_SIZE, unpack } from "./library";
import {
  type Point,
  type Spot,
  type View,
  clampView,
  cluster,
  levelOf,
  project,
  viewOf,
  zoomView,
} from "./map";
import { type World, drawWorld, prepare } from "./map-drawing";
import { EMPTY, searchAddress } from "./search";
import type { Size } from "./zoom";

const PAGE = "#karte";
const MARKER = 60;
/** Movements below this many pixels are still a tap. */
const TAP = 8;
const TILE_DELAY = 150;

/** Without a position, the map shows all photos. */
export function mapAddress(longitude?: number, latitude?: number): string {
  if (longitude === undefined || latitude === undefined) return PAGE;
  const { x, y } = project(longitude, latitude);
  return viewAddress({ x, y, scale: 256 * 2 ** 8 });
}

export function isMap(hash: string): boolean {
  return hash === PAGE || hash.startsWith(`${PAGE}?`);
}

/** The view is part of the address, so it is still there after a look at the photos. */
function viewAddress({ x, y, scale }: View): string {
  return `${PAGE}?${x.toFixed(6)},${y.toFixed(6)},${Math.round(scale)}`;
}

function viewIn(hash: string): View | null {
  const [x, y, scale] = hash.slice(PAGE.length + 1).split(",").map(Number);
  return x && y && scale ? { x, y, scale } : null;
}

interface Props {
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** All photos with a position on a world map that needs no other service */
export function MapPage({ state, onError }: Props) {
  const area = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [screen, setScreen] = useState<Size | null>(null);
  const [view, setView] = useState<View | null>(() => viewIn(location.hash));
  const [world, setWorld] = useState<World | null>(null);
  const [found, setFound] = useState<{ run: string; spots: Spot[] } | null>(null);
  const [problem, setProblem] = useState("");
  const edits = useEdits();

  useEffect(() => {
    let current = true;
    fetch(mapUrl)
      .then((answer) => answer.json())
      .then((data) => current && setWorld(prepare(data)))
      .catch(() => current && setProblem("Die Karte lässt sich gerade nicht laden."));
    return () => {
      current = false;
    };
  }, []);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.positions().then(
      ({ run, positions }) => current && setFound({ run, spots: positions.map(spotOf) }),
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      },
    );
    return () => {
      current = false;
    };
  }, [state, onError]);

  useLayoutEffect(() => {
    const element = area.current;
    if (!element) return;
    window.scrollTo(0, 0);
    const measure = () =>
      setScreen({ width: element.clientWidth, height: element.clientHeight });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (screen && found) {
      setView((old) => (old ? clampView(old, screen) : viewOf(found.spots, screen)));
    }
  }, [screen, found]);

  // Groups depend on the zoom level only, so nothing changes while the map moves.
  const step = view ? Math.round(levelOf(view) * 3) / 3 : 0;
  const clusters = useMemo(
    () => cluster(found?.spots ?? [], (MARKER + 6) / (256 * 2 ** step)),
    [found, step],
  );
  const visible =
    view && screen
      ? clusters.flatMap((item) => {
          const left = (item.x - view.x) * view.scale + screen.width / 2;
          const top = (item.y - view.y) * view.scale + screen.height / 2;
          const inside =
            left > -MARKER &&
            top > -MARKER &&
            left < screen.width + MARKER &&
            top < screen.height + MARKER;
          return inside ? [{ ...item, left, top }] : [];
        })
      : [];
  const tiles = useTiles(found?.run, visible.map(({ photo }) => photo));

  const dark = useDark();
  useLayoutEffect(() => {
    if (!canvas.current || !world || !view || !screen) return;
    const markers = visible.map(({ left, top }) => ({ left, top, size: MARKER }));
    drawWorld(canvas.current, world, view, screen, markers);
  }, [world, view, screen, clusters, dark]);

  useEffect(() => {
    if (!view) return;
    // Safari allows only a limited number of changes in a short time.
    const timer = setTimeout(
      () => history.replaceState(history.state, "", viewAddress(view)),
      300,
    );
    return () => clearTimeout(timer);
  }, [view]);

  const change = (next: (view: View, screen: Size) => View) =>
    setView((old) => (old && screen ? next(old, screen) : old));
  const zoom = (factor: number, at: Point = { x: 0, y: 0 }) =>
    change((old, size) => zoomView(old, factor, at, size));
  const move = (x: number, y: number) =>
    change((old, size) =>
      clampView({ ...old, x: old.x - x / old.scale, y: old.y - y / old.scale }, size),
    );
  const touch = useTouch(area, move, zoom);

  function open(photos: (typeof visible)[number]) {
    if (view) history.replaceState(history.state, "", viewAddress(view));
    // Positions are rounded, so the edge needs a little space.
    const edge = 0.001;
    const [west, south, east, north] = photos.box;
    const box = [west - edge, south - edge, east + edge, north + edge];
    location.hash = searchAddress({ ...EMPTY, box: box.map((part) => part.toFixed(4)).join(",") });
  }

  return (
    <main class="map">
      <header>
        <h1>Karte</h1>
        <nav>
          <a class="button" href={searchAddress()}>
            Suche
          </a>
          <a class="button" href="#">
            Fotos
          </a>
        </nav>
      </header>
      <div ref={area} class="world" {...touch}>
        <canvas ref={canvas} aria-hidden="true" />
        {visible.map(({ photo, left, top, count: size, box }) => {
          const url = tiles.get(photo);
          return (
            <button
              key={photo}
              type="button"
              class="marker"
              aria-label={count(size, "Bild", "Bilder")}
              style={{ transform: `translate(${left}px, ${top}px) translate(-50%, -50%)` }}
              onClick={() => open({ photo, left, top, count: size, box, x: 0, y: 0 })}
            >
              {url && (
                <img
                  src={url}
                  alt=""
                  draggable={false}
                  style={{ transform: `rotate(${edits.get(photo).rotation}deg)` }}
                />
              )}
              {size > 1 && <b>{number.format(size)}</b>}
            </button>
          );
        })}
        <div class="buttons">
          <button type="button" class="round" aria-label="Vergrößern" onClick={() => zoom(2)}>
            +
          </button>
          <button type="button" class="round" aria-label="Verkleinern" onClick={() => zoom(0.5)}>
            −
          </button>
        </div>
        {(problem || found?.spots.length === 0) && (
          <p role="status">{problem || "Noch keine Bilder mit Ortsangabe."}</p>
        )}
      </div>
    </main>
  );
}

function spotOf([longitude, latitude, count, photo]: Position): Spot {
  return { ...project(longitude, latitude), longitude, latitude, count, photo };
}

/** Moving with one finger or the mouse, zooming with two fingers or the wheel */
function useTouch(
  area: { current: HTMLElement | null },
  move: (x: number, y: number) => void,
  zoom: (factor: number, at: Point) => void,
) {
  const points = useRef(new Map<number, Point>());
  const start = useRef<Point | null>(null);
  const relative = (event: MouseEvent): Point => {
    const box = area.current?.getBoundingClientRect();
    if (!box) return { x: 0, y: 0 };
    return {
      x: event.clientX - box.left - box.width / 2,
      y: event.clientY - box.top - box.height / 2,
    };
  };
  const latest = useRef({ zoom, relative });
  latest.current = { zoom, relative };

  useEffect(() => {
    const element = area.current;
    if (!element) return;
    // Not passive, because the page itself must not zoom.
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      const { zoom, relative } = latest.current;
      zoom(Math.exp(-event.deltaY * (event.ctrlKey ? 0.01 : 0.002)), relative(event));
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, [area]);

  const up = ({ pointerId }: PointerEvent) => {
    points.current.delete(pointerId);
  };
  return {
    onPointerDown: (event: PointerEvent) => {
      if (event.button) return;
      const point = relative(event);
      points.current.set(event.pointerId, point);
      start.current = points.current.size === 1 ? point : null;
    },
    onPointerMove: (event: PointerEvent) => {
      const old = points.current.get(event.pointerId);
      if (!old) return;
      const point = relative(event);
      if (start.current) {
        const { x, y } = start.current;
        if (Math.hypot(point.x - x, point.y - y) < TAP) return;
        start.current = null;
      }
      // From now on it is no tap on a marker anymore, because the area gets the click.
      area.current?.setPointerCapture(event.pointerId);
      points.current.set(event.pointerId, point);
      const other = [...points.current].find(([id]) => id !== event.pointerId)?.[1];
      if (!other) return move(point.x - old.x, point.y - old.y);
      const apart = (one: Point) => Math.max(1, Math.hypot(one.x - other.x, one.y - other.y));
      // The finger that rests keeps its spot.
      zoom(apart(point) / apart(old), other);
      move((point.x - old.x) / 2, (point.y - old.y) / 2);
    },
    onPointerUp: up,
    onPointerCancel: up,
    onDblClick: (event: MouseEvent) => {
      if (event.target instanceof HTMLCanvasElement) zoom(2, relative(event));
    },
  };
}

function useDark(): boolean {
  const query = matchMedia("(prefers-color-scheme: dark)");
  const [dark, setDark] = useState(query.matches);
  useEffect(() => {
    const update = () => setDark(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return dark;
}

/** Tiles of the photos on the screen. Loaded ones stay until the page closes. */
function useTiles(run: string | undefined, wanted: string[]): Map<string, string> {
  const [tiles, setTiles] = useState(new Map<string, string>());
  const known = useRef(new Map<string, string>());
  const missing = wanted.filter((id) => !known.current.has(id)).slice(0, PACK_SIZE);
  const key = missing.join(",");
  useEffect(() => {
    if (!run || !key) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      const ids = key.split(",");
      try {
        const pack = unpack(await api.tiles(run, ids, controller.signal));
        if (controller.signal.aborted) return;
        ids.forEach((id, index) => {
          const tile = pack[index];
          known.current.set(id, tile ? URL.createObjectURL(tile) : "");
        });
        setTiles(new Map(known.current));
      } catch {
        // The markers also work without pictures.
      }
    }, TILE_DELAY);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [run, key]);
  useEffect(
    () => () => {
      for (const url of known.current.values()) if (url) URL.revokeObjectURL(url);
    },
    [],
  );
  return tiles;
}
