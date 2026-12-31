import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { type EditField, type Photo, previewUrl } from "./api";
import { useEdits } from "./edits-hook";
import { photoDate, photoName } from "./format";
import { Gestures } from "./gestures";
import { Heart, Rotate } from "./icons";
import { type Layout, type Position, neighbor } from "./layout";
import type { Library } from "./library";
import { type Size, fit } from "./zoom";

const SLIDE_GAP = 16;
const DURATION = 220;
/** How long a message stays */
const NOTICE = 5000;
/** Used until the size of a photo is known */
const UNKNOWN: Size = { width: 4, height: 3 };

interface Props {
  layout: Layout;
  library: Library;
  position: Position;
  onMove: (position: Position) => void;
  onClose: () => void;
  /** A photo could not be loaded. The session may have ended. */
  onProblem: () => void;
}

export function Viewer({ layout, library, position, onMove, onClose, onProblem }: Props) {
  const dialog = useRef<HTMLDivElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const [bars, setBars] = useState(true);
  const [screen, setScreen] = useState(screenSize);

  const photo = library.photo(position.month, offsetOf(layout, position) + position.index);
  const slides = ([-1, 0, 1] as const).flatMap((step) => {
    const place = step ? neighbor(layout, position, step) : position;
    return place ? [{ step, place }] : [];
  });

  const edits = useEdits();
  const { favorite, rotation } = edits.get(photo?.[0] ?? "");
  const [notice, setNotice] = useState<{ text: string; undo?: () => void } | null>(null);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), NOTICE);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => setNotice(null), [position.month, position.index]);

  function change(field: EditField, value: number) {
    if (!photo) return;
    setNotice(null);
    edits.change(photo[0], field, value).catch(() => {
      setNotice({ text: "Die Änderung wurde nicht gespeichert." });
      onProblem();
    });
  }
  const toggleFavorite = () => change("favorite", favorite ? 0 : 1);
  function rotate() {
    if (!photo?.[2]) return;
    change("rotation", (rotation + 90) % 360);
    const undo = () => change("rotation", rotation);
    setNotice({ text: "Gedreht. Das Original bleibt unverändert.", undo });
  }

  /** The gestures live longer than one render and always need the latest values. */
  const latest = useRef({ position, photo, rotation, layout, onMove, onClose, screen });
  latest.current = { position, photo, rotation, layout, onMove, onClose, screen };
  /** Finishes a running change of photos at once. */
  const settle = useRef<(() => void) | null>(null);

  const [gestures] = useState(() => {
    const goTo = (step: -1 | 1) => {
      const next = neighbor(latest.current.layout, latest.current.position, step);
      if (!next || !track.current) return;
      settle.current?.();
      const timer = setTimeout(() => settle.current?.(), DURATION);
      settle.current = () => {
        clearTimeout(timer);
        settle.current = null;
        latest.current.onMove(next);
      };
      move(track.current, -step * (latest.current.screen.width + SLIDE_GAP), 0, true);
    };
    return new Gestures({
      screen: () => latest.current.screen,
      frame: () => fit(sizeOf(latest.current.photo, latest.current.rotation), latest.current.screen),
      canStep: (step) => neighbor(latest.current.layout, latest.current.position, step) !== null,
      step: goTo,
      tap: () => setBars((shown) => !shown),
      close: () => latest.current.onClose(),
      draw: ({ zoom, swipe, drop }, animate) => {
        if (!track.current || !dialog.current) return;
        move(track.current, swipe, drop, animate);
        dialog.current.style.setProperty("--shade", String(1 - Math.min(0.7, drop / 500)));
        const frame = track.current.querySelector<HTMLElement>("[data-current] .frame");
        if (!frame) return;
        frame.style.transition = animate ? `transform ${duration()}ms` : "none";
        frame.style.transform = `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`;
      },
    });
  });

  // Every photo starts fitted and in the middle.
  useLayoutEffect(() => {
    for (const frame of track.current?.querySelectorAll<HTMLElement>(".frame") ?? []) {
      frame.style.transform = "";
    }
    gestures.reset();
  }, [gestures, position.month, position.index, rotation, screen]);

  useEffect(() => {
    const resize = () => setScreen(screenSize());
    window.addEventListener("resize", resize);
    dialog.current?.focus();
    return () => {
      window.removeEventListener("resize", resize);
      settle.current = null;
      gestures.stop();
    };
  }, [gestures]);

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    // Not passive, because the page itself must neither scroll nor zoom.
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      const vertical = Math.abs(event.deltaY) > Math.abs(event.deltaX);
      if (event.ctrlKey || vertical) gestures.wheel(relative(event), event.deltaY);
    };
    // Otherwise the browser sees a scroll with momentum and swallows the next tap.
    const touch = (event: TouchEvent) => event.preventDefault();
    element.addEventListener("wheel", wheel, { passive: false });
    element.addEventListener("touchmove", touch, { passive: false });
    return () => {
      element.removeEventListener("wheel", wheel);
      element.removeEventListener("touchmove", touch);
    };
  }, [gestures]);

  function step(direction: -1 | 1) {
    settle.current?.();
    const next = neighbor(latest.current.layout, latest.current.position, direction);
    if (next) onMove(next);
  }

  function key(event: KeyboardEvent) {
    const action = {
      Escape: onClose,
      ArrowLeft: () => step(-1),
      ArrowRight: () => step(1),
      f: toggleFavorite,
      r: rotate,
      "+": () => gestures.zoomTo(gestures.zoom.scale * 1.5),
      "-": () => gestures.zoomTo(gestures.zoom.scale / 1.5),
    }[event.key];
    if (!action || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    action();
  }

  return (
    <div
      ref={dialog}
      class={bars ? "viewer" : "viewer bare"}
      role="dialog"
      aria-modal="true"
      aria-label={photo ? photoName(photo) : "Großansicht"}
      tabIndex={-1}
      onKeyDown={key}
    >
      <div
        ref={track}
        class="track"
        onPointerDown={(event) => {
          if (event.button) return;
          settle.current?.();
          event.currentTarget.setPointerCapture(event.pointerId);
          gestures.down(event.pointerId, relative(event), event.timeStamp);
        }}
        onPointerMove={(event) =>
          gestures.move(event.pointerId, relative(event), event.timeStamp)
        }
        onPointerUp={(event) => gestures.up(event.pointerId, event.timeStamp)}
        onPointerCancel={(event) => gestures.up(event.pointerId, event.timeStamp, true)}
      >
        {slides.map(({ step: side, place }) => {
          const shown = library.photo(place.month, offsetOf(layout, place) + place.index);
          return (
            <div
              key={`${place.month}/${place.index}`}
              class="slide"
              data-current={side === 0 ? "" : undefined}
              aria-hidden={side !== 0}
              style={{ left: `${side * (screen.width + SLIDE_GAP)}px` }}
            >
              <Slide
                photo={shown}
                rotation={edits.get(shown?.[0] ?? "").rotation}
                tile={library.tile(place.month, place.index)}
                screen={screen}
                onProblem={onProblem}
              />
            </div>
          );
        })}
      </div>
      <div class="bar">
        <button type="button" class="round" aria-label="Schließen" onClick={onClose}>
          ✕
        </button>
        <p>
          {photo && photoDate(photo)}
          {photo?.[6] && <small>{photo[6]}</small>}
        </p>
        <button
          type="button"
          class="round"
          aria-label="Nach rechts drehen"
          disabled={!photo?.[2]}
          onClick={rotate}
        >
          <Rotate />
        </button>
        <button
          type="button"
          class="round"
          aria-label="Favorit"
          aria-pressed={favorite === 1}
          disabled={!photo}
          onClick={toggleFavorite}
        >
          <Heart filled={favorite === 1} />
        </button>
      </div>
      <p class="notice" role="status" hidden={!notice}>
        {notice?.text}
        {notice?.undo && (
          <button type="button" onClick={notice.undo}>
            Rückgängig
          </button>
        )}
      </p>
      {slides.map(
        ({ step: side }) =>
          side !== 0 && (
            <button
              key={side}
              type="button"
              class={side < 0 ? "round side previous" : "round side next"}
              aria-label={side < 0 ? "Vorheriges Bild" : "Nächstes Bild"}
              onClick={() => step(side)}
            >
              {side < 0 ? "‹" : "›"}
            </button>
          ),
      )}
    </div>
  );
}

interface SlideProps {
  photo: Photo | undefined;
  rotation: number;
  tile: string | null | undefined;
  screen: Size;
  onProblem: () => void;
}

/** The tile stands in until the preview is there. It shows the middle of the photo. */
function Slide({ photo, rotation, tile, screen, onProblem }: SlideProps) {
  const [state, setState] = useState<"loading" | "loaded" | "failed">("loading");
  const id = photo?.[0];
  useLayoutEffect(() => setState("loading"), [id]);

  if (!photo) return null;
  if (!photo[2]) {
    const text = photo[3]
      ? "Videos lassen sich noch nicht abspielen."
      : "Dieses Bild ist nicht lesbar.";
    return <p>{text}</p>;
  }
  const size = fit(sizeOf(photo, rotation), screen);
  const lying = rotation % 180 !== 0;
  // The frame has the final shape. The images inside turn around their middle.
  const turned = {
    width: `${lying ? size.height : size.width}px`,
    height: `${lying ? size.width : size.height}px`,
    transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
  };
  return (
    <div
      class="frame"
      style={{
        width: `${size.width}px`,
        height: `${size.height}px`,
        backgroundColor: `#${photo[2]}`,
      }}
    >
      {tile && state !== "loaded" && (
        <img src={tile} alt="" class="stand-in" draggable={false} style={turned} />
      )}
      {state === "failed" ? (
        <p>Das Bild lässt sich gerade nicht laden.</p>
      ) : (
        <img
          src={previewUrl(photo)}
          alt={photoName(photo)}
          class={state}
          style={turned}
          decoding="async"
          draggable={false}
          onLoad={() => setState("loaded")}
          onError={() => {
            setState("failed");
            onProblem();
          }}
        />
      )}
    </div>
  );
}

function screenSize(): Size {
  return { width: window.innerWidth, height: window.innerHeight };
}

function sizeOf(photo: Photo | undefined, rotation: number): Size {
  const { width, height } =
    photo?.[4] && photo[5] ? { width: photo[4], height: photo[5] } : UNKNOWN;
  return rotation % 180 ? { width: height, height: width } : { width, height };
}

function offsetOf(layout: Layout, { month }: Position): number {
  return layout.sections.find((section) => section.month === month)?.offset ?? 0;
}

function relative(event: MouseEvent) {
  return { x: event.clientX - window.innerWidth / 2, y: event.clientY - window.innerHeight / 2 };
}

function duration(): number {
  return matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : DURATION;
}

function move(element: HTMLElement, x: number, y: number, animate: boolean) {
  element.style.transition = animate ? `transform ${duration()}ms ease-out` : "none";
  element.style.transform = `translate(${x}px, ${y}px)`;
}
