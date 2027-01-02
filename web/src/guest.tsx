import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { type GuestAlbum, type GuestPhoto, imageAddress, loadAlbum, sendPassword } from "./guest-api";
import { count, day, takenAt } from "./format";
import { t } from "./i18n";

type State = GuestAlbum | "loading" | "locked" | "gone" | "failed";

/** One shared album for somebody without an account */
export function GuestPage({ address }: { address: string }) {
  const [state, setState] = useState<State>("loading");
  const [key, setKey] = useState("");
  const [open, setOpen] = useState<number | null>(null);

  async function load(key: string) {
    setState("loading");
    const answer = await loadAlbum(address, key);
    setKey(key);
    if (answer.state === "ok") {
      document.title = answer.value.name;
      setState(answer.value);
    } else setState(answer.state === "wait" ? "failed" : answer.state);
  }
  useEffect(() => void load(""), [address]);

  // The back gesture closes the large view, not the page.
  useEffect(() => {
    const back = () => setOpen(null);
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);

  if (state === "loading") return <main aria-busy="true" />;
  if (state === "locked") return <PasswordForm address={address} onKey={load} />;
  if (state === "gone") {
    return (
      <main class="message">
        <h1>{t("This link is not valid")}</h1>
        <p>{t("It has expired or was withdrawn. Please ask the person who sent it to you.")}</p>
      </main>
    );
  }
  if (state === "failed") {
    return (
      <main class="message">
        <h1>{t("The photos cannot be loaded")}</h1>
        <button type="button" onClick={() => void load(key)}>
          {t("Try again")}
        </button>
      </main>
    );
  }
  const image = (name: string, small?: boolean) => imageAddress(address, key, name, small);
  return (
    <>
      <main inert={open !== null}>
        <h1>{state.name}</h1>
        <p class="dim">
          {count(state.photos.length, t("photo"), t("photos"))} ·{" "}
          {t("Link valid until {date}", { date: day(state.until) })}
        </p>
        <ul>
          {state.photos.map(({ name, color, date, text }, index) => (
            <li key={name}>
              <button
                type="button"
                aria-label={t("Open photo {number}", { number: index + 1 })}
                style={{ backgroundColor: `#${color}` }}
                onClick={() => {
                  history.pushState(null, "");
                  setOpen(index);
                }}
              >
                <img src={image(name, true)} alt={text || (date ? takenAt(date) : "")} loading="lazy" decoding="async" />
              </button>
            </li>
          ))}
        </ul>
      </main>
      {open !== null && <Large photos={state.photos} first={open} image={image} onClose={() => history.back()} />}
    </>
  );
}

interface LargeProps {
  photos: GuestPhoto[];
  first: number;
  image: (name: string) => string;
  onClose: () => void;
}

/** Swiping and zooming are those of the browser. */
function Large({ photos, first, image, onClose }: LargeProps) {
  const track = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(first);
  const photo = photos[index];

  useLayoutEffect(() => {
    const element = track.current;
    element?.scrollTo({ left: first * element.clientWidth, behavior: "instant" });
    element?.focus();
  }, [first]);
  const go = (step: number) =>
    track.current?.scrollTo({ left: (index + step) * track.current.clientWidth, behavior: "smooth" });

  // Turning the device changes the width of all slides.
  const shown = useRef(index);
  shown.current = index;
  useEffect(() => {
    const element = track.current;
    if (!element) return;
    const observer = new ResizeObserver(() =>
      element.scrollTo({ left: shown.current * element.clientWidth, behavior: "instant" }),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      class="large"
      role="dialog"
      aria-modal="true"
      aria-label={t("Photo")}
      onKeyDown={({ key }) => {
        if (key === "Escape") onClose();
        if (key === "ArrowLeft") go(-1);
        if (key === "ArrowRight") go(1);
      }}
    >
      <div
        ref={track}
        class="track"
        tabIndex={-1}
        onScroll={({ currentTarget }) => setIndex(Math.round(currentTarget.scrollLeft / currentTarget.clientWidth))}
      >
        {photos.map(({ name, color, size: [width, height], text }, place) => (
          <div key={name}>
            {Math.abs(place - index) < 3 && (
              <img
                src={image(name)}
                alt={text ?? ""}
                width={width}
                height={height}
                style={{ backgroundColor: `#${color}` }}
              />
            )}
          </div>
        ))}
      </div>
      <button type="button" class="close" aria-label={t("Close")} onClick={onClose}>
        ✕
      </button>
      {index > 0 && (
        <button type="button" class="previous" aria-label={t("Previous photo")} onClick={() => go(-1)}>
          ‹
        </button>
      )}
      {index < photos.length - 1 && (
        <button type="button" class="next" aria-label={t("Next photo")} onClick={() => go(1)}>
          ›
        </button>
      )}
      {photo && (photo.date || photo.text) && (
        <p>
          {photo.text && <span>{photo.text}</span>}
          {photo.date && <small>{takenAt(photo.date)}</small>}
        </p>
      )}
    </div>
  );
}

function PasswordForm({ address, onKey }: { address: string; onKey: (key: string) => Promise<void> }) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(event: SubmitEvent) {
    event.preventDefault();
    const password = String(new FormData(event.currentTarget as HTMLFormElement).get("password"));
    setBusy(true);
    const answer = await sendPassword(address, password);
    setBusy(false);
    if (answer.state === "ok") await onKey(answer.value.key);
    else if (answer.state === "locked") setProblem(t("The password is wrong."));
    else if (answer.state === "wait") {
      setProblem(t("Too many attempts. Please wait {count}.", { count: count(answer.seconds, t("second"), t("seconds")) }));
    } else setProblem(t("That did not work. Please try again."));
  }

  return (
    <main class="message">
      <h1>{t("This album has a password")}</h1>
      <form onSubmit={send}>
        <label>
          {t("Password")}
          <input name="password" type="password" autocomplete="off" required />
        </label>
        <p role="alert">{problem}</p>
        <button type="submit" disabled={busy}>
          {t("Show photos")}
        </button>
      </form>
    </main>
  );
}
