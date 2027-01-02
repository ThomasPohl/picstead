import { type RefObject, createPortal } from "preact/compat";
import { useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from "preact/hooks";
import type { Album, Overview, Photo } from "./api";
import { useBackToClose } from "./back-hook";
import type { Collected } from "./collecting";
import { useCollecting } from "./collecting-hook";
import { useEdits } from "./edits-hook";
import { monthName, photoName, playTime } from "./format";
import {
  type Anchor,
  type Layout,
  type Position,
  type Range,
  anchorAt,
  anchorTop,
  createLayout,
  afterRemoval,
  exists,
  neighbor,
  scrollTo,
  visibleRanges,
} from "./layout";
import { type Library, PACK_SIZE, type PackKey } from "./library";
import { Heart, Play, Stack } from "./icons";
import { Scrubber } from "./scrubber";
import type { StackTools } from "./stack-page";
import { type Settings, storedSettings } from "./slideshow";
import { Slideshow, SlideshowDialog } from "./slideshow-view";
import { Viewer } from "./viewer";
import { t } from "./i18n";

const COLUMNS = { narrow: [2, 3, 5, 8], wide: [4, 6, 9, 12] };
/** Width of the timeline itself, without the navigation next to it */
const WIDE = 660;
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
  /** A photo could not be loaded. The session may have ended. */
  onProblem: () => void;
  /** Only on the page of a stack */
  stack?: StackTools | undefined;
  /** Only on the page of an album */
  album?: Album | null | undefined;
  /** Only where all photos have this tag */
  tag?: string | undefined;
  /** Only where all photos show this person */
  person?: string | undefined;
}

export function Timeline({ months, library, position, onProblem, stack, album, tag, person }: Props) {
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
  const [show, setShow] = useState<{ settings: Settings; start: Position | null } | null>(null);
  const [asking, setAsking] = useState(false);
  const { open, setOpen, leave } = useOpenPhoto(library, layout, show !== null, () => setShow(null));
  const collecting = useCollecting({ album, tag, person });
  // The page of a stack has other uses for its photos.
  const selected = stack ? null : collecting.collected;
  const close = (shown = open) => {
    const target = shown && scrollTo(layout, shown, top, screen);
    if (target !== null) window.scrollTo(0, target + start);
    setOpen(null);
    setShow(null);
  };
  useLoading(library, layout, width ? top : null, open);

  // The photo that was open last keeps the focus for keyboards and screen readers.
  const last = useRef<Position | null>(null);
  useEffect(() => {
    if (!open && last.current) {
      const { month, index } = last.current;
      const selector = `[data-photo="${month}/${index}"]`;
      list.current?.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true });
    }
    last.current = open;
  }, [open]);

  return (
    <>
      <div class="zoom">
        <button
          type="button"
          class="round"
          aria-label={t("Show more photos")}
          disabled={zoom === COLUMNS.narrow.length - 1}
          onClick={() => changeZoom(1)}
        >
          −
        </button>
        <button
          type="button"
          class="round"
          aria-label={t("Show larger photos")}
          disabled={zoom === 0}
          onClick={() => changeZoom(-1)}
        >
          +
        </button>
        {!stack && !selected && (
          <button type="button" class="round play" aria-label={t("Slideshow")} onClick={() => setAsking(true)}>
            <Play />
          </button>
        )}
        {!stack && (
          <button
            type="button"
            class="select"
            aria-pressed={selected !== null}
            onClick={selected ? collecting.stop : collecting.start}
          >
            {selected ? t("Done") : t("Select")}
          </button>
        )}
      </div>
      <div ref={list} class="timeline" style={{ height: `${layout.height}px` }}>
        {drawn.map((range) => (
          <Month
            key={range.section.month}
            range={range}
            layout={layout}
            library={library}
            onOpen={setOpen}
            selected={selected}
            onToggle={collecting.toggle}
          />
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
      {asking && (
        <SlideshowDialog
          onClose={() => setAsking(false)}
          onStart={(settings) => {
            setAsking(false);
            setShow({ settings, start: null });
          }}
        />
      )}
      {show &&
        createPortal(
          <Slideshow
            layout={layout}
            library={library}
            settings={show.settings}
            start={show.start}
            onClose={close}
            onProblem={onProblem}
          />,
          document.body,
        )}
      {open &&
        !show &&
        createPortal(
          <Viewer
            layout={layout}
            library={library}
            position={open}
            onMove={setOpen}
            onClose={() => close()}
            onSlideshow={() => setShow({ settings: storedSettings(), start: open })}
            onLeaving={leave}
            onProblem={onProblem}
            stack={stack}
          />,
          document.body,
        )}
    </>
  );
}

/** The photo in the full-screen view. The back gesture of the device closes it. */
function useOpenPhoto(library: Library, layout: Layout, isShow: boolean, endShow: () => void) {
  const [open, setOpen] = useState<Position | null>(null);
  /** Where to go on when the open photo has left the timeline */
  const next = useRef<Position | null>(null);
  const latest = useRef(layout);
  latest.current = layout;
  const isOpen = open !== null || isShow;

  useBackToClose(isOpen, () => {
    setOpen(null);
    endShow();
  });

  // A newer index may count differently, so the position would show another photo.
  useEffect(
    () => () => {
      const place = next.current;
      next.current = null;
      setOpen((old) => (old && place && exists(latest.current, place) ? place : null));
    },
    [library],
  );
  const leave = (leaving: boolean) => {
    next.current = open && leaving ? afterRemoval(layout, open) : null;
  };
  return { open, setOpen, leave };
}

interface MonthProps {
  range: Range;
  layout: Layout;
  library: Library;
  onOpen: (position: Position) => void;
  selected: Collected | null;
  onToggle: (photos: Photo[]) => void;
}

function Month({ range, layout, library, onOpen, selected, onToggle }: MonthProps) {
  const { section, first, end } = range;
  const edits = useEdits();
  const cells = [];
  for (let index = first; index < end; index++) {
    const photo = library.photo(section.month, section.offset + index);
    const url = library.tile(section.month, index);
    const edit = edits.get(photo?.[0] ?? "");
    const chosen = photo && selected?.has(photo[0]);
    const name = photo ? photoName(photo) + (edit.favorite ? t(", favorite") : "") : "";
    cells.push(
      <button
        key={index}
        type="button"
        class={chosen ? "cell chosen" : "cell"}
        aria-pressed={selected ? chosen : undefined}
        data-photo={`${section.month}/${index}`}
        disabled={!photo}
        style={{ backgroundColor: photo?.[2] ? `#${photo[2]}` : "" }}
        onClick={() => {
          if (selected && photo) onToggle([photo]);
          else onOpen({ month: section.month, index });
        }}
      >
        {url && (
          <img
            src={url}
            alt={name}
            decoding="async"
            draggable={false}
            style={{ transform: edit.rotation ? `rotate(${edit.rotation}deg)` : "" }}
          />
        )}
        {photo && !photo[2] && (
          <span role="img" aria-label={name}>
            {photo[3] ? "▶" : "?"}
          </span>
        )}
        {photo?.[2] && photo[3] === 1 && (
          <b aria-hidden="true">{photo[7] ? playTime(photo[7]) : "▶"}</b>
        )}
        {photo && photo[8] > 0 && (
          <em aria-hidden="true">
            {photo[8]} <Stack />
          </em>
        )}
        {edit.favorite === 1 && (
          <i aria-hidden="true">
            <Heart filled />
          </i>
        )}
        {selected && <u aria-hidden="true">{chosen && "✓"}</u>}
      </button>,
    );
  }
  const month: Photo[] = [];
  if (selected) {
    for (let index = 0; index < section.count; index++) {
      const photo = library.photo(section.month, section.offset + index);
      if (photo) month.push(photo);
    }
  }
  const complete = month.length > 0 && month.every(([id]) => selected?.has(id));
  return (
    <section style={{ top: `${section.top}px`, height: `${section.height}px` }}>
      <h2>
        {monthName(section.month)}
        {selected && (
          <button type="button" disabled={!month.length} onClick={() => onToggle(month)}>
            {complete ? t("None") : t("All")}
            <span class="hidden"> {t("from")} {monthName(section.month)}</span>
          </button>
        )}
      </h2>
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
function useLoading(
  library: Library,
  layout: Layout,
  top: number | null,
  open: Position | null,
) {
  const latest = useRef<() => void>(() => {});
  latest.current = () => {
    if (top === null) return;
    const screen = window.innerHeight;
    const around = open ? [open, neighbor(layout, open, 1), neighbor(layout, open, -1)] : [];
    // The visible part first, then a little more than is drawn.
    library.want([
      ...around.flatMap((place) => (place ? [packOf(place)] : [])),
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
  }, [library, layout, top, open]);
  useEffect(() => () => clearTimeout(timer.current), []);
}

function packOf({ month, index }: Position): PackKey {
  return { month, number: Math.floor(index / PACK_SIZE) };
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

