import { createPortal } from "preact/compat";
import { useEffect, useRef, useState } from "preact/hooks";
import type { Photo } from "./api";
import { useBackToClose } from "./back-hook";
import { useEdits } from "./edits-hook";
import { number } from "./format";
import { Gestures } from "./gestures";
import { Slide, needsOriginal, sizeOf } from "./slide";
import { type Size, fit } from "./zoom";
import { t } from "./i18n";

interface Item {
  photo: Photo;
  title: string;
  detail: string;
}

interface Props {
  /** Two photos */
  items: Item[];
  keep?: string;
  /** Without it, the photos can only be looked at. */
  onKeep?: ((photo: string) => void) | undefined;
  /** Shows another photo instead of the second one. */
  onNext?: (() => void) | undefined;
  onClose: () => void;
}

export function pixels([, , , , width, height]: Photo): string {
  return width && height ? `${number.format(width)} × ${number.format(height)}` : "";
}

/** Two photos next to each other. Zooming and moving one of them does the same with the other. */
export function Compare({ items, keep = t("Keep only this one"), onKeep, onNext, onClose }: Props) {
  const edits = useEdits();
  const dialog = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState<Size | null>(null);
  const [sharp, setSharp] = useState(false);
  useBackToClose(true, onClose);

  const views = () => [...(dialog.current?.querySelectorAll<HTMLElement>(".view") ?? [])];
  const turned = (photo: Photo) => edits.get(photo[0]).rotation;
  const latest = useRef({ items, turned });
  latest.current = { items, turned };
  const [gestures] = useState(() => {
    const screen = () => {
      const [view] = views();
      return { width: view?.clientWidth || 1, height: view?.clientHeight || 1 };
    };
    /** Large enough for both, so that the corners of each can be reached */
    const frame = () => {
      const { items, turned } = latest.current;
      const sizes = items.map(({ photo }) => fit(sizeOf(photo, turned(photo)), screen()));
      return {
        width: Math.max(...sizes.map(({ width }) => width)),
        height: Math.max(...sizes.map(({ height }) => height)),
      };
    };
    return new Gestures({
      screen,
      frame,
      canStep: () => false,
      step: () => {},
      tap: () => {},
      close: () => {},
      draw: ({ zoom }, animate) => {
        for (const view of views()) {
          const slide = view.firstElementChild as HTMLElement;
          slide.style.transition = animate ? "transform 0.2s" : "";
          slide.style.transform = `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`;
        }
        const { items, turned } = latest.current;
        setSharp(
          items.some(({ photo }) => needsOriginal(photo, turned(photo), screen(), zoom.scale)),
        );
      },
    });
  });

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.focus();
    const resize = () => {
      const [view] = views();
      if (view) setRoom({ width: view.clientWidth, height: view.clientHeight });
      gestures.reset();
    };
    const wheel = (event: WheelEvent) => {
      const view = viewOf(event);
      if (!view) return;
      event.preventDefault();
      gestures.wheel(relative(event, view), event.deltaY);
    };
    resize();
    window.addEventListener("resize", resize);
    element.addEventListener("wheel", wheel, { passive: false });
    return () => {
      window.removeEventListener("resize", resize);
      element.removeEventListener("wheel", wheel);
      gestures.stop();
    };
  }, [gestures]);

  return createPortal(
    <div
      ref={dialog}
      class="viewer compare"
      role="dialog"
      aria-modal="true"
      aria-label={t("Compare two photos")}
      tabIndex={-1}
      onKeyDown={({ key }) => {
        if (key === "Escape") onClose();
        if (key === "+") gestures.zoomTo(gestures.zoom.scale * 1.5);
        if (key === "-") gestures.zoomTo(gestures.zoom.scale / 1.5);
      }}
    >
      {items.map(({ photo, title, detail }, index) => (
        <section key={photo[0]} aria-label={t("Photo {value}", { value: index + 1 })}>
          <div
            class="view"
            onPointerDown={(event) => {
              if (event.button) return;
              event.currentTarget.setPointerCapture(event.pointerId);
              gestures.down(
                event.pointerId,
                relative(event, event.currentTarget),
                event.timeStamp,
              );
            }}
            onPointerMove={(event) =>
              gestures.move(event.pointerId, relative(event, event.currentTarget), event.timeStamp)
            }
            onPointerUp={(event) => gestures.up(event.pointerId, event.timeStamp)}
            onPointerCancel={(event) => gestures.up(event.pointerId, event.timeStamp, true)}
          >
            <div class="slide">
              {room && (
                <Slide
                  photo={photo}
                  rotation={turned(photo)}
                  tile={undefined}
                  screen={room}
                  margin={0}
                  sharp={sharp}
                  playing={false}
                  onPlay={() => {}}
                  onEnd={() => {}}
                  onProblem={() => {}}
                />
              )}
            </div>
          </div>
          <footer>
            <p>
              {title}
              <small>{detail}</small>
            </p>
            {onNext && index === 1 && (
              <button type="button" onClick={onNext}>
                {t("Next")}
              </button>
            )}
            {onKeep && (
              <button type="button" onClick={() => onKeep(photo[0])}>
                {keep}
              </button>
            )}
          </footer>
        </section>
      ))}
      <button type="button" class="round close" aria-label={t("Close")} onClick={onClose}>
        ✕
      </button>
    </div>,
    document.body,
  );
}

function viewOf({ target }: Event): HTMLElement | null {
  return target instanceof Element ? target.closest<HTMLElement>(".view") : null;
}

/** Measured from the middle of the view, as the geometry in zoom.ts expects */
function relative(event: MouseEvent, view: HTMLElement) {
  const { left, top, width, height } = view.getBoundingClientRect();
  return { x: event.clientX - left - width / 2, y: event.clientY - top - height / 2 };
}
