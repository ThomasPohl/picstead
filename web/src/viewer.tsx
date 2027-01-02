import { useContext, useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import type { EditField } from "./api";
import { useEdits } from "./edits-hook";
import { useFaces } from "./face-names";
import { isExpert } from "./expert";
import { errorText, photoDate, photoName } from "./format";
import { Gestures } from "./gestures";
import { Heart, Info, Play, Rotate, Share, Stack, Trash } from "./icons";
import { InfoSheet } from "./info";
import { type Layout, type Position, neighbor } from "./layout";
import type { Library } from "./library";
import { useRawFaces } from "./raw-data";
import { MayChange, MayDelete } from "./rights";
import { ShareDialog } from "./share-dialog";
import { Slide, needsOriginal, screenSize, sizeOf } from "./slide";
import { useNotify } from "./notify";
import { type StackTools, stackAddress } from "./stack-page";
import { fit } from "./zoom";
import { t } from "./i18n";
import { townName } from "./names";

const SLIDE_GAP = 16;
const DURATION = 220;
/** How long a message stays */
const NOTICE = 5000;

interface Props {
  layout: Layout;
  library: Library;
  position: Position;
  onMove: (position: Position) => void;
  onClose: () => void;
  /** Starts with the current photo */
  onSlideshow: () => void;
  /** The photo is about to leave the timeline. The view then goes on with the next one. */
  onLeaving: (leaving: boolean) => void;
  /** A photo could not be loaded. The session may have ended. */
  onProblem: () => void;
  stack?: StackTools | undefined;
}

export function Viewer({ layout, library, position, onMove, onClose, onSlideshow, onLeaving, onProblem, stack }: Props) {
  const dialog = useRef<HTMLDivElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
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
  /** What was asked for on the current photo: more pixels, the video itself, all details */
  const [sharp, setSharp] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [details, setDetails] = useState(false);
  const [sharing, setSharing] = useState(false);
  /** Only a mouse can point at a face without opening or moving anything. */
  const [mouse, setMouse] = useState(false);
  const [expert] = useState(isExpert);
  // Names may change in the details, so they load again afterwards.
  const faces = useFaces(photo, mouse && !details && !expert);
  const rawFaces = useRawFaces(photo, expert && !details && photo?.[3] === 0);
  useLayoutEffect(() => {
    setNotice(null);
    setSharp(false);
    setPlaying(false);
  }, [position.month, position.index]);

  const mayChange = useContext(MayChange);
  function change(field: EditField, value: number) {
    if (!photo || !mayChange) return;
    setNotice(null);
    edits.change(photo[0], field, value).catch(() => {
      setNotice({ text: t("The change was not saved.") });
      onProblem();
    });
  }
  const toggleFavorite = () => change("favorite", favorite ? 0 : 1);
  function rotate() {
    if (!photo?.[2] || !mayChange) return;
    change("rotation", (rotation + 90) % 360);
    const undo = () => change("rotation", rotation);
    setNotice({ text: t("Rotated. The original remains unchanged."), undo });
  }

  const notify = useNotify();
  const mayDelete = useContext(MayDelete);
  const [deleting, setDeleting] = useState(false);
  /** Only this one photo, also if it is the cover of a stack */
  async function trash() {
    if (!photo || deleting || !mayDelete) return;
    const [id] = photo;
    const mark = async (value: 0 | 1) => {
      // Not `change`, which refuses the last copy. Here somebody has looked at the photo.
      await edits.changeMany([id], "trash", value);
      onProblem();
    };
    const failed = (error: unknown) => notify({ text: errorText(error) });
    setDeleting(true);
    setDetails(false);
    onLeaving(true);
    try {
      await mark(1);
      notify({ text: t("Moved to the trash."), undo: () => void mark(0).catch(failed) });
    } catch (error) {
      onLeaving(false);
      failed(error);
    }
    setDeleting(false);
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
        const { photo, rotation, screen } = latest.current;
        if (needsOriginal(photo, rotation, screen, zoom.scale)) setSharp(true);
        const frame = track.current.querySelector<HTMLElement>("[data-current] .frame");
        if (!frame) return;
        frame.style.transition = animate ? `transform ${duration()}ms` : "none";
        frame.style.transform = `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`;
        // Names keep their size.
        frame.style.setProperty("--zoom", String(zoom.scale));
      },
    });
  });

  // Every photo starts fitted and in the middle.
  useLayoutEffect(() => {
    for (const frame of track.current?.querySelectorAll<HTMLElement>(".frame") ?? []) {
      frame.style.transform = "";
      frame.style.removeProperty("--zoom");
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
      if (isOutsideTrack(event)) return;
      event.preventDefault();
      const vertical = Math.abs(event.deltaY) > Math.abs(event.deltaX);
      if (event.ctrlKey || vertical) gestures.wheel(relative(event), event.deltaY);
    };
    // Otherwise the browser sees a scroll with momentum and swallows the next tap.
    const touch = (event: TouchEvent) => {
      if (!isOutsideTrack(event)) event.preventDefault();
    };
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
    // A video has its own keys.
    if (event.target instanceof HTMLVideoElement && event.key !== "Escape") return;
    const action = {
      Escape: details ? () => setDetails(false) : onClose,
      i: () => setDetails((shown) => !shown),
      ArrowLeft: () => step(-1),
      ArrowRight: () => step(1),
      f: toggleFavorite,
      r: rotate,
      Delete: trash,
      "+": () => gestures.zoomTo(gestures.zoom.scale * 1.5),
      "-": () => gestures.zoomTo(gestures.zoom.scale / 1.5),
    }[event.key];
    if (!action || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    void action();
  }

  return (
    <div
      ref={dialog}
      class={`viewer${bars ? "" : " bare"}${playing ? " playing" : ""}`}
      role="dialog"
      aria-modal="true"
      aria-label={photo ? photoName(photo) : t("Large view")}
      tabIndex={-1}
      onKeyDown={key}
    >
      <div
        ref={track}
        class="track"
        onPointerDown={(event) => {
          if (event.button || isOutsideTrack(event)) return;
          settle.current?.();
          event.currentTarget.setPointerCapture(event.pointerId);
          gestures.down(event.pointerId, relative(event), event.timeStamp);
        }}
        onPointerMove={(event) => {
          if (event.pointerType === "mouse") setMouse(true);
          gestures.move(event.pointerId, relative(event), event.timeStamp);
        }}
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
                margin={bar.current?.offsetHeight ?? 0}
                sharp={side === 0 && sharp}
                faces={side === 0 ? faces : []}
                rawFaces={side === 0 ? rawFaces : []}
                playing={side === 0 && playing}
                onPlay={() => {
                  setBars(true);
                  setPlaying(true);
                }}
                onEnd={() => setPlaying(false)}
                onProblem={onProblem}
              />
            </div>
          );
        })}
      </div>
      <div class="bar" ref={bar}>
        <button type="button" class="round" aria-label={t("Close")} onClick={onClose}>
          ✕
        </button>
        <p>
          {photo && photoDate(photo)}
          {photo?.[6] && <small>{photo[10] ? t("probably {name}", { name: townName(photo[6]) }) : townName(photo[6])}</small>}
        </p>
        {!stack && (
          <button type="button" class="round" aria-label={t("Slideshow from here")} onClick={onSlideshow}>
            <Play />
          </button>
        )}
      </div>
      <div class="bar tools">
        {photo?.[9] === 1 && (
          <div class="choices">
            <button type="button" onClick={() => setPlaying(true)}>
              <Play /> {t("Play live")}
            </button>
          </div>
        )}
        {photo && photo[8] > 0 && (
          <div class="choices">
            {/* Replaces the entry of this view, so that "back" leads to the timeline. */}
            <button type="button" onClick={() => location.replace(stackAddress(photo[0]))}>
              <Stack /> {t("Stack of {count} photos", { count: photo[8] })}
            </button>
          </div>
        )}
        {photo && stack && (
          <div class="choices">
            {photo[0] === stack.cover ? (
              <span>{t("Cover photo")}</span>
            ) : (
              <button type="button" onClick={() => stack.onCover(photo[0])}>
                {t("Use as cover photo")}
              </button>
            )}
            {photo[0] !== stack.first && (
              <button type="button" onClick={() => stack.onSplit(photo[0])}>
                {t("Split off from here")}
              </button>
            )}
          </div>
        )}
        <button
          type="button"
          class="round"
          aria-label={t("Share")}
          disabled={!photo}
          onClick={() => setSharing(true)}
        >
          <Share />
        </button>
        {mayChange && (
          <button
            type="button"
            class="round"
            aria-label={t("Rotate right")}
            disabled={!photo?.[2]}
            onClick={rotate}
          >
            <Rotate />
          </button>
        )}
        <button
          type="button"
          class="round"
          aria-label={t("All details")}
          aria-expanded={details}
          disabled={!photo}
          onClick={() => setDetails(!details)}
        >
          <Info />
        </button>
        {mayChange && (
          <button
            type="button"
            class="round"
            aria-label={t("Favorite")}
            aria-pressed={favorite === 1}
            disabled={!photo}
            onClick={toggleFavorite}
          >
            <Heart filled={favorite === 1} />
          </button>
        )}
        {mayDelete && (
          <button
            type="button"
            class="round"
            aria-label={t("Move to trash")}
            disabled={!photo || deleting}
            onClick={() => void trash()}
          >
            <Trash />
          </button>
        )}
      </div>
      <p class="notice" role="status" hidden={!notice}>
        {notice?.text}
        {notice?.undo && (
          <button type="button" onClick={notice.undo}>
            {t("Undo")}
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
              aria-label={side < 0 ? t("Previous photo") : t("Next photo")}
              onClick={() => step(side)}
            >
              {side < 0 ? "‹" : "›"}
            </button>
          ),
      )}
      {sharing && photo && <ShareDialog photos={[photo]} onClose={() => setSharing(false)} />}
      {details && photo && (
        <InfoSheet
          key={photo[0]}
          photo={photo}
          onClose={() => setDetails(false)}
          onChanged={onProblem}
        />
      )}
    </div>
  );
}

function offsetOf(layout: Layout, { month }: Position): number {
  return layout.sections.find((section) => section.month === month)?.offset ?? 0;
}

/** Videos with their controls and the details handle touches themselves. */
function isOutsideTrack({ target }: Event): boolean {
  return target instanceof Element && target.closest("video, .sheet, .play") !== null;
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
