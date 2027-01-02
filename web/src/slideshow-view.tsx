import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { type Photo, originalUrl, previewUrl } from "./api";
import { useEdits } from "./edits-hook";
import { photoDate, photoName } from "./format";
import { Pause, Play } from "./icons";
import type { Layout, Position } from "./layout";
import { type Library, PACK_SIZE } from "./library";
import { townName } from "./names";
import { Dialog } from "./selection";
import { screenSize, sizeOf, turned } from "./slide";
import {
  ORDERS,
  type Order,
  SECONDS,
  type Settings,
  placeOf,
  positionAt,
  sequence,
  storeSettings,
  storedSettings,
} from "./slideshow";
import { t } from "./i18n";
import { fit } from "./zoom";

/** How long the buttons stay after a tap */
const BARS = 3000;
/** The details of so many photos are loaded ahead. */
const AHEAD = 3;
/** A photo that does not come does not stop the others. */
const PATIENCE = 15_000;

const ORDER_NAMES: Record<Order, string> = {
  oldest: t("Oldest first"),
  newest: t("Newest first"),
  random: t("Mixed"),
};

interface DialogProps {
  onStart: (settings: Settings) => void;
  onClose: () => void;
}

export function SlideshowDialog({ onStart, onClose }: DialogProps) {
  const [settings, setSettings] = useState(storedSettings);
  return (
    <Dialog title={t("Slideshow")} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          storeSettings(settings);
          onStart(settings);
        }}
      >
        <label>
          {t("Order")}
          <select
            value={settings.order}
            onChange={({ currentTarget: { value } }) =>
              setSettings({ ...settings, order: ORDERS.find((order) => order === value) ?? "oldest" })
            }
          >
            {ORDERS.map((order) => (
              <option key={order} value={order}>
                {ORDER_NAMES[order]}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("Time for each photo")}
          <select
            value={settings.seconds}
            onChange={({ currentTarget }) => setSettings({ ...settings, seconds: Number(currentTarget.value) })}
          >
            {SECONDS.map((seconds) => (
              <option key={seconds} value={seconds}>
                {t("{seconds} seconds", { seconds })}
              </option>
            ))}
          </select>
        </label>
        <label class="check">
          <input
            type="checkbox"
            checked={settings.sound}
            onChange={({ currentTarget }) => setSettings({ ...settings, sound: currentTarget.checked })}
          />
          {t("Play videos with sound")}
        </label>
        <p class="choices">
          <button type="submit" class="primary">
            {t("Start")}
          </button>
        </p>
      </form>
    </Dialog>
  );
}

interface Props {
  layout: Layout;
  library: Library;
  settings: Settings;
  /** Begins with this photo, otherwise with the first one of the order */
  start: Position | null;
  /** With the photo that was shown last */
  onClose: (last: Position | null) => void;
  onProblem: () => void;
}

/** Plays all photos of the timeline by itself, again and again. */
export function Slideshow({ layout, library, settings, start, onClose, onProblem }: Props) {
  const element = useRef<HTMLDivElement>(null);
  const order = useMemo(() => sequence(layout, settings.order), [contentsOf(layout), settings.order]);
  const [step, setStep] = useState(() => {
    const place = start && placeOf(layout, start);
    return place === null ? 0 : Math.max(0, order.indexOf(place));
  });
  const [screen, setScreen] = useState(screenSize);
  const [paused, setPaused] = useState(false);
  const [bars, setBars] = useState(true);
  /** Counts taps, so that each one shows the buttons for the whole time again */
  const [touched, setTouched] = useState(0);

  const at = (number: number) => {
    const place = order[((number % order.length) + order.length) % order.length];
    return place === undefined ? null : positionAt(layout, place);
  };
  const photoAt = (position: Position | null) => {
    const section = position && layout.sections.find(({ month }) => month === position.month);
    return section ? library.photo(section.month, section.offset + position.index) : undefined;
  };
  const position = at(step);
  const photo = photoAt(position);
  const next = photoAt(at(step + 1));

  useEffect(() => {
    const places = Array.from({ length: AHEAD + 1 }, (_, number) => at(step + number));
    library.want(places.flatMap((place) => (place ? [{ month: place.month, number: Math.floor(place.index / PACK_SIZE) }] : [])));
  }, [library, step, order]);

  const nextUrl = next?.[2] ? previewUrl(next) : null;
  useEffect(() => {
    // The browser keeps it until it is needed.
    if (nextUrl) new Image().src = nextUrl;
  }, [nextUrl]);

  const close = () => onClose(position);
  const latest = useRef(close);
  latest.current = close;
  const go = (by: -1 | 1) => setStep((old) => (old + by + order.length) % order.length);

  useWholeScreen(element, latest);
  useScreenOn();
  useEffect(() => {
    const resize = () => setScreen(screenSize());
    window.addEventListener("resize", resize);
    element.current?.focus();
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    setBars(true);
    if (paused) return;
    const timer = setTimeout(() => setBars(false), BARS);
    return () => clearTimeout(timer);
  }, [touched, paused]);

  function key(event: KeyboardEvent) {
    const action = {
      Escape: close,
      " ": () => setPaused((old) => !old),
      ArrowLeft: () => go(-1),
      ArrowRight: () => go(1),
    }[event.key];
    if (!action || event.ctrlKey || event.metaKey) return;
    // A button that has the focus reacts to the space bar itself.
    if (event.key === " " && event.target instanceof HTMLButtonElement) return;
    event.preventDefault();
    action();
  }

  return (
    <div
      ref={element}
      class={`viewer slideshow${bars ? "" : " bare"}`}
      role="dialog"
      aria-modal="true"
      aria-label={t("Slideshow")}
      tabIndex={-1}
      onKeyDown={key}
      onPointerMove={(event) => {
        if (event.pointerType === "mouse") setTouched((count) => count + 1);
      }}
      onClick={() => setTouched((count) => count + 1)}
    >
      <Stage
        photo={photo}
        step={step}
        seconds={settings.seconds}
        sound={settings.sound}
        paused={paused}
        screen={screen}
        onDone={() => go(1)}
        onProblem={onProblem}
      />
      <div class="bar">
        <button type="button" class="round" aria-label={t("Close")} onClick={close}>
          ✕
        </button>
        <p>
          {photo && photoDate(photo)}
          {photo?.[6] && <small>{townName(photo[6])}</small>}
        </p>
      </div>
      <div class="bar tools">
        <button type="button" class="round" aria-label={t("Previous photo")} onClick={() => go(-1)}>
          ‹
        </button>
        <button
          type="button"
          class="round"
          aria-label={paused ? t("Continue") : t("Pause")}
          onClick={() => setPaused(!paused)}
        >
          {paused ? <Play /> : <Pause />}
        </button>
        <button type="button" class="round" aria-label={t("Next photo")} onClick={() => go(1)}>
          ›
        </button>
      </div>
    </div>
  );
}

/** Changes if photos come or go, but not with the size of the window */
const contentsOf = (layout: Layout) => layout.sections.map(({ month, count }) => `${month}:${count}`).join();

interface StageProps {
  photo: Photo | undefined;
  step: number;
  seconds: number;
  sound: boolean;
  paused: boolean;
  screen: { width: number; height: number };
  onDone: () => void;
  onProblem: () => void;
}

/** What is on the screen, and what was there before */
interface Shown {
  key: string;
  photo: Photo | null;
  before: { key: string; photo: Photo } | null;
}

/** The current photo fades in while the one before fades out. */
function Stage({ photo, step, seconds, sound, paused, screen, onDone, onProblem }: StageProps) {
  const edits = useEdits();
  const [shown, setShown] = useState<Shown | null>(null);
  const key = photo ? `${step}/${photo[0]}` : "";
  const isReady = key !== "" && shown?.key === key;
  const isVideo = photo?.[3] === 1;
  const isUnreadable = photo !== undefined && !photo[2] && !isVideo;

  const done = useRef(onDone);
  done.current = onDone;
  useEffect(() => {
    // A video ends by itself. Everything else gets its time as soon as it is there.
    if (paused || (isVideo && isReady)) return;
    const time = isUnreadable ? 0 : isReady ? seconds * 1000 : PATIENCE;
    const timer = setTimeout(() => done.current(), time);
    return () => clearTimeout(timer);
  }, [key, isReady, isVideo, isUnreadable, paused, seconds]);

  const ready = (still: Photo | null) =>
    setShown((old) => {
      if (old?.key === key) return old;
      return { key, photo: still, before: old?.photo ? { key: old.key, photo: old.photo } : null };
    });
  const look = (one: Photo) => {
    const { rotation } = edits.get(one[0]);
    return turned(fit(sizeOf(one, rotation), screen), rotation);
  };
  const before = isReady ? shown?.before : shown?.photo && { key: shown.key, photo: shown.photo };
  return (
    <div class="stage">
      {before && (
        <img
          key={before.key}
          src={previewUrl(before.photo)}
          alt=""
          class={isReady ? "gone" : ""}
          style={look(before.photo)}
        />
      )}
      {photo && isVideo && (
        <Film
          key={key}
          photo={photo}
          style={look(photo)}
          sound={sound}
          paused={paused}
          onReady={() => ready(null)}
          onEnd={onDone}
        />
      )}
      {photo?.[2] && !isVideo && (
        <img
          key={key}
          src={previewUrl(photo)}
          alt={photoName(photo)}
          class={isReady ? "" : "gone"}
          style={look(photo)}
          onLoad={() => ready(photo)}
          onError={onProblem}
        />
      )}
    </div>
  );
}

interface FilmProps {
  photo: Photo;
  style: Record<string, string>;
  sound: boolean;
  paused: boolean;
  onReady: () => void;
  onEnd: () => void;
}

function Film({ photo, style, sound, paused, onReady, onEnd }: FilmProps) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const element = video.current;
    if (!element) return;
    if (paused) {
      element.pause();
      return;
    }
    element.play().catch((error: unknown) => {
      // Some browsers only allow sound right after a tap. Without it, the video still plays.
      if (!(error instanceof DOMException) || error.name !== "NotAllowedError" || element.muted) return;
      element.muted = true;
      element.play().catch(() => undefined);
    });
  }, [paused]);
  return (
    <video
      ref={video}
      src={originalUrl(photo)}
      poster={photo[2] ? previewUrl(photo) : undefined}
      aria-label={photoName(photo)}
      style={style}
      muted={!sound}
      playsInline
      onPlaying={onReady}
      onEnded={onEnd}
      // There may be no playable version yet.
      onError={onEnd}
    />
  );
}

/** Uses the whole screen where the browser can. Leaving it, for example with Escape, ends the show. */
function useWholeScreen(element: { current: HTMLElement | null }, close: { current: () => void }) {
  useEffect(() => {
    let used = false;
    const left = () => {
      if (document.fullscreenElement) used = true;
      else if (used) close.current();
    };
    document.addEventListener("fullscreenchange", left);
    // Not on the iPhone. There, the page already fills the screen if it is on the Home Screen.
    element.current?.requestFullscreen?.().catch(() => undefined);
    return () => {
      document.removeEventListener("fullscreenchange", left);
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined);
    };
  }, []);
}

/** Keeps the screen on. The browser forgets it whenever the page was hidden. */
function useScreenOn() {
  useEffect(() => {
    let lock: WakeLockSentinel | null = null;
    let gone = false;
    const ask = () => {
      if (document.visibilityState !== "visible") return;
      navigator.wakeLock?.request("screen").then(
        (granted) => {
          if (gone) void granted.release();
          else lock = granted;
        },
        () => undefined, // for example with a low battery
      );
    };
    ask();
    document.addEventListener("visibilitychange", ask);
    return () => {
      gone = true;
      document.removeEventListener("visibilitychange", ask);
      void lock?.release();
    };
  }, []);
}
