import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { createPortal } from "preact/compat";
import { ApiError, type Photo, type ReviewKind, type SearchResult, api } from "./api";
import { useBackToClose } from "./back-hook";
import { useEdits } from "./edits-hook";
import { count, errorText, number, photoDate, photoName } from "./format";
import { Slide, screenSize } from "./slide";
import { useTiles } from "./tiles-hook";

const PAGE = "#durchsehen?";

export const REVIEWS: [kind: ReviewKind, title: string][] = [
  ["screenshots", "Screenshots"],
  ["blurry", "Unscharfe Bilder"],
];

export function reviewAddress(kind: ReviewKind): string {
  return PAGE + kind;
}

export function reviewOf(hash: string): ReviewKind | null {
  return REVIEWS.find(([kind]) => hash === reviewAddress(kind))?.[0] ?? null;
}

type Decision = "trash" | "keep";

interface Props {
  kind: ReviewKind;
  /** Changes with every new index and every change of the trash */
  state: string | undefined;
  onChanged: () => Promise<void>;
  onError: (error: unknown) => void;
}

/** Suggestions for sorting out. Every photo is decided by hand, one after the other. */
export function ReviewPage({ kind, state, onChanged, onError }: Props) {
  const edits = useEdits();
  const [found, setFound] = useState<SearchResult | null>(null);
  const [problem, setProblem] = useState("");
  /** In the order in which they were made, so that the last one can be taken back */
  const [decided, setDecided] = useState<{ photo: string; decision: Decision }[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  /** Counts visits to the full-screen view. Older suggestions may follow after each. */
  const [round, setRound] = useState(0);
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.review(kind).then(
      (loaded) => {
        if (!current) return;
        setFound(loaded);
        // Those still in the answer were decided after it was made.
        const listed = new Set(loaded.photos.map(([id]) => id));
        setDecided((old) => old.filter(({ photo }) => listed.has(photo)));
      },
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      },
    );
    return () => {
      current = false;
    };
  }, [kind, state, round, onError]);

  const all = found?.photos ?? [];
  const done = new Set(decided.map(({ photo }) => photo));
  const waiting = all.filter(([id]) => !done.has(id));
  const tiles = useTiles(found?.run, waiting.map(([id]) => id));

  function save(photo: string, decision: Decision, value: 0 | 1) {
    setProblem("");
    edits.change(photo, decision, value, true).catch(() => {
      // The photo is back in the list, or gone from it as before.
      setDecided((old) =>
        value
          ? old.filter((entry) => entry.photo !== photo)
          : [...old, { photo, decision }],
      );
      setProblem("Eine Entscheidung wurde nicht gespeichert.");
    });
  }

  function decide(photo: string, decision: Decision) {
    const index = waiting.findIndex(([id]) => id === photo);
    // The next one, or the first of those that were skipped
    const next = waiting[index + 1] ?? waiting.find(([id]) => id !== photo);
    setDecided((old) => [...old, { photo, decision }]);
    save(photo, decision, 1);
    if (next) setOpen(next[0]);
    else close();
  }

  function undo() {
    const last = decided.at(-1);
    if (!last) return;
    setDecided((old) => old.slice(0, -1));
    save(last.photo, last.decision, 0);
    setOpen(last.photo);
  }

  function close() {
    setOpen(null);
    // Waits until everything is saved, because the changes go out one after the other.
    void edits
      .settled()
      .then(onChanged)
      .then(() => setRound((old) => old + 1));
  }

  const title = REVIEWS.find(([name]) => name === kind)?.[1];
  const shown = all.find(([id]) => id === open);
  return (
    <main class="photos" aria-busy={!found}>
      <header>
        <h1>{title}</h1>
        <a class="button" href="#aufraeumen">
          Aufräumen
        </a>
      </header>
      <p class="dim">
        Tippe ein Bild an und entscheide. Der Papierkorb blendet Bilder nur aus, die Dateien bleiben
        auf dem Datenspeicher. „Behalten“ heißt, dass ein Bild hier nicht mehr erscheint.
      </p>
      {found && (
        <p role="status" class="dim">
          {waiting.length ? summary(waiting.length, found) : "Hier gibt es nichts zu entscheiden."}
        </p>
      )}
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      <div class="tiles">
        {waiting.map((photo) => {
          const url = tiles.get(photo[0]);
          const { rotation } = edits.get(photo[0]);
          return (
            <button
              key={photo[0]}
              type="button"
              class="cell"
              aria-label={photoName(photo)}
              style={{ backgroundColor: `#${photo[2]}` }}
              onClick={() => setOpen(photo[0])}
            >
              {url && <img src={url} alt="" style={{ transform: `rotate(${rotation}deg)` }} />}
            </button>
          );
        })}
      </div>
      {shown &&
        createPortal(
          <Decide
            photo={shown}
            rotation={edits.get(shown[0]).rotation}
            tile={tiles.get(shown[0])}
            left={waiting.length}
            problem={problem}
            canUndo={decided.length > 0}
            onDecide={(decision) => decide(shown[0], decision)}
            onUndo={undo}
            onClose={close}
          />,
          document.body,
        )}
    </main>
  );
}

function summary(waiting: number, { total, photos }: SearchResult): string {
  const text = count(waiting, "Vorschlag", "Vorschläge");
  if (total === photos.length) return text;
  return `${text}, ${number.format(total - photos.length)} ältere folgen danach`;
}

interface DecideProps {
  photo: Photo;
  rotation: number;
  tile: string | undefined;
  left: number;
  problem: string;
  canUndo: boolean;
  onDecide: (decision: Decision) => void;
  onUndo: () => void;
  onClose: () => void;
}

function Decide({ photo, rotation, tile, left, problem, canUndo, ...actions }: DecideProps) {
  const { onDecide, onUndo, onClose } = actions;
  const dialog = useRef<HTMLDivElement>(null);
  const [screen, setScreen] = useState(screenSize);
  useBackToClose(true, onClose);
  useEffect(() => {
    dialog.current?.focus();
    const resize = () => setScreen(screenSize());
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  return (
    <div
      ref={dialog}
      class="viewer"
      role="dialog"
      aria-modal="true"
      aria-label={photoName(photo)}
      tabIndex={-1}
      onKeyDown={({ key }) => key === "Escape" && onClose()}
    >
      <div class="slide">
        <Slide
          key={photo[0]}
          photo={photo}
          rotation={rotation}
          tile={tile}
          screen={screen}
          margin={0}
          sharp={false}
          playing={false}
          onPlay={() => {}}
          onEnd={() => {}}
          onProblem={() => {}}
        />
      </div>
      <div class="bar">
        <button type="button" class="round" aria-label="Schließen" onClick={onClose}>
          ✕
        </button>
        <p>
          {photoDate(photo)}
          <small>{problem || `Noch ${number.format(left)}`}</small>
        </p>
        <button type="button" disabled={!canUndo} onClick={onUndo}>
          Rückgängig
        </button>
      </div>
      <div class="bar tools">
        <button type="button" onClick={() => onDecide("trash")}>
          In den Papierkorb
        </button>
        <button type="button" onClick={() => onDecide("keep")}>
          Behalten
        </button>
      </div>
    </div>
  );
}
