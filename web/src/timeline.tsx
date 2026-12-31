import type { RefObject } from "preact";
import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from "preact/hooks";
import type { Overview } from "./api";
import { monthName, photoName } from "./format";
import {
  type Anchor,
  type Layout,
  type Range,
  anchorAt,
  anchorTop,
  createLayout,
  visibleRanges,
} from "./layout";
import { type Library, PACK_SIZE, type PackKey } from "./library";
import { Scrubber } from "./scrubber";

const COLUMNS = { narrow: [2, 3, 5, 8], wide: [4, 6, 9, 12] };
const WIDE = 900;
const STORAGE_KEY = "picstead-zoom";
/** Loading follows the scroll position with this delay in milliseconds. */
const LOAD_DELAY = 80;

function storedZoom(): number {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY) ?? 1);
    return value in COLUMNS.narrow ? value : 1;
  } catch {
    return 1; // private mode
  }
}

interface Props {
  months: Overview["months"];
  library: Library;
  /** Survives a visit to the account page */
  position: RefObject<number | null>;
}

export function Timeline({ months, library, position }: Props) {
  const list = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [zoom, setZoom] = useState(storedZoom);
  const [, redraw] = useReducer((count: number) => count + 1, 0);

  const columns = COLUMNS[width >= WIDE ? "wide" : "narrow"][zoom] ?? 3;
  const layout = useMemo(() => createLayout(months, columns, width), [months, columns, width]);
  const start = list.current?.offsetTop ?? 0;
  const top = window.scrollY - start;

  useLayoutEffect(() => {
    const element = list.current;
    if (!element) return;
    const measure = () => setWidth(element.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    let frame = 0;
    const update = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!list.current) return; // already left for another page
        position.current = window.scrollY;
        redraw(null);
      });
    };
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, [position]);

  // Keep the same photo in place when columns or width change.
  const focus = useRef<{ anchor: Anchor; y: number } | null>(null);
  const previous = useRef<Layout | null>(null);
  useLayoutEffect(() => {
    if (!width) return;
    const old = previous.current;
    previous.current = layout;
    if (!old) {
      window.scrollTo(0, position.current ?? 0);
    } else if (old !== layout && (position.current ?? 0) > start) {
      const y = focus.current?.y ?? 0;
      const anchor =
        focus.current?.anchor ?? anchorAt(old, (position.current ?? 0) - start + y);
      if (anchor) window.scrollTo(0, anchorTop(layout, anchor) + start - y);
    }
    focus.current = null;
    redraw(null);
  }, [layout, width, start, position]);

  function changeZoom(step: number, y = window.innerHeight / 2) {
    const next = zoom + step;
    if (!(next in COLUMNS.narrow)) return;
    const anchor = anchorAt(layout, window.scrollY - start + y);
    if (anchor) focus.current = { anchor, y };
    setZoom(next);
    try {
      localStorage.setItem(STORAGE_KEY, String(next));
    } catch {
      // Private mode: the choice lasts until the page is closed.
    }
  }
  usePinch(list, changeZoom);

  const screen = window.innerHeight;
  const drawn = width ? visibleRanges(layout, top - screen / 2, top + screen * 1.5) : [];
  useLoading(library, layout, width ? top : null);

  return (
    <>
      <div class="zoom">
        <button
          type="button"
          class="round"
          aria-label="Mehr Bilder zeigen"
          disabled={zoom === COLUMNS.narrow.length - 1}
          onClick={() => changeZoom(1)}
        >
          −
        </button>
        <button
          type="button"
          class="round"
          aria-label="Bilder größer zeigen"
          disabled={zoom === 0}
          onClick={() => changeZoom(-1)}
        >
          +
        </button>
      </div>
      <div ref={list} class="timeline" style={{ height: `${layout.height}px` }}>
        {drawn.map((range) => (
          <Month key={range.section.month} range={range} layout={layout} library={library} />
        ))}
      </div>
      {layout.height > screen * 2 && (
        <Scrubber
          layout={layout}
          top={top}
          screen={screen}
          onJump={(y) => window.scrollTo(0, y + start)}
        />
      )}
    </>
  );
}

function Month({ range, layout, library }: { range: Range; layout: Layout; library: Library }) {
  const { section, first, end } = range;
  const cells = [];
  for (let index = first; index < end; index++) {
    const photo = library.photo(section.month, section.offset + index);
    const url = library.tile(section.month, index);
    const name = photo ? photoName(photo) : "";
    cells.push(
      <div key={index} class="cell" style={{ backgroundColor: photo?.[2] ? `#${photo[2]}` : "" }}>
        {url && <img src={url} alt={name} decoding="async" draggable={false} />}
        {photo && !photo[2] && (
          <span role="img" aria-label={name}>
            {photo[3] ? "▶" : "?"}
          </span>
        )}
      </div>,
    );
  }
  return (
    <section style={{ top: `${section.top}px`, height: `${section.height}px` }}>
      <h2>{monthName(section.month)}</h2>
      <div
        class="grid"
        style={{
          transform: `translateY(${(first / layout.columns) * layout.row}px)`,
          gridTemplateColumns: `repeat(${layout.columns}, minmax(0, 1fr))`,
        }}
      >
        {cells}
      </div>
    </section>
  );
}

/** Asks for the packs around the visible area, but not at every step of a fast scroll. */
function useLoading(library: Library, layout: Layout, top: number | null) {
  const latest = useRef<() => void>(() => {});
  latest.current = () => {
    if (top === null) return;
    const screen = window.innerHeight;
    // The visible part first, then a little more than is drawn.
    library.want([
      ...packsIn(visibleRanges(layout, top, top + screen)),
      ...packsIn(visibleRanges(layout, top + screen, top + screen * 2.5)),
      ...packsIn(visibleRanges(layout, top - screen, top)),
    ]);
  };
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    timer.current ??= setTimeout(() => {
      timer.current = undefined;
      latest.current();
    }, LOAD_DELAY);
  }, [library, layout, top]);
  useEffect(() => () => clearTimeout(timer.current), []);
}

export function packsIn(ranges: Range[]): PackKey[] {
  return ranges.flatMap(({ section, first, end }) => {
    const packs: PackKey[] = [];
    if (end <= first) return packs;
    const last = Math.floor((end - 1) / PACK_SIZE);
    for (let number = Math.floor(first / PACK_SIZE); number <= last; number++) {
      packs.push({ month: section.month, number });
    }
    return packs;
  });
}

function usePinch(list: RefObject<HTMLElement | null>, zoom: (step: number, y: number) => void) {
  const latest = useRef(zoom);
  latest.current = zoom;
  useEffect(() => {
    const element = list.current;
    if (!element) return;
    let distance = 0;
    const move = (event: TouchEvent) => {
      const [one, two] = event.touches;
      if (!one || !two) {
        distance = 0;
        return;
      }
      event.preventDefault(); // not the zoom of the whole page
      const now = Math.hypot(one.clientX - two.clientX, one.clientY - two.clientY);
      distance ||= now;
      const scale = now / distance;
      if (scale > 1.3 || scale < 1 / 1.3) {
        distance = now;
        latest.current(scale > 1 ? -1 : 1, (one.clientY + two.clientY) / 2);
      }
    };
    const end = () => {
      distance = 0;
    };
    element.addEventListener("touchmove", move, { passive: false });
    element.addEventListener("touchend", end);
    return () => {
      element.removeEventListener("touchmove", move);
      element.removeEventListener("touchend", end);
    };
  }, [list]);
}

