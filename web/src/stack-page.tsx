import { useContext, useEffect, useMemo, useRef, useState } from "preact/hooks";
import { ApiError, type StackResult, api } from "./api";
import { useEdits } from "./edits-hook";
import { count } from "./format";
import { useLibrary } from "./library-hook";
import { MayChange } from "./rights";
import { arrange } from "./search";
import { Timeline } from "./timeline";
import { PageHeader } from "./page-header";
import { t } from "./i18n";

const PAGE = "#stack?photo=";

export function stackAddress(photo: string): string {
  return PAGE + encodeURIComponent(photo);
}

/** The photo whose stack an address shows, or null if it belongs to another page */
export function stackOf(hash: string): string | null {
  return hash.startsWith(PAGE) ? decodeURIComponent(hash.slice(PAGE.length)) : null;
}

interface Props {
  photo: string;
  /** Changes with every new index and every change of a stack */
  state: string | undefined;
  onChanged: () => Promise<void>;
  onError: (error: unknown) => void;
}

interface Change {
  photo: string;
  field: "cover" | "split";
  value: number;
}

/** All photos of a stack, to choose the cover or to correct the stack */
export function StackPage({ photo, state, onChanged, onError }: Props) {
  const edits = useEdits();
  const [found, setFound] = useState<StackResult | "missing" | null>(null);
  const [notice, setNotice] = useState<{ text: string; undo?: () => void } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.stack(photo).then(
      (loaded) => current && setFound(loaded),
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 404) setFound("missing");
        else onError(error);
      },
    );
    return () => {
      current = false;
    };
  }, [photo, state, onError]);

  async function save(changes: Change[], text: string, undo?: Change[]) {
    setBusy(true);
    setNotice(null);
    const results = await Promise.allSettled(
      changes.map((change) => edits.change(change.photo, change.field, change.value)),
    );
    if (results.some(({ status }) => status === "rejected")) {
      setNotice({ text: t("Not everything was saved. Please try again.") });
    } else if (text) {
      setNotice(undo ? { text, undo: () => void save(undo, "") } : { text });
    }
    await onChanged();
    setBusy(false);
  }

  const result = found === "missing" ? null : found;
  // Newest first. A stack always starts at its oldest photo.
  const ids = result?.photos.map(([id]) => id) ?? [];
  const cover = result?.cover ?? null;
  const split = (photos: string[], text: string) => {
    const changes = (value: number) =>
      photos.map((photo): Change => ({ photo, field: "split", value }));
    void save(changes(1), text, changes(0));
  };

  const mayChange = useContext(MayChange);
  const tools: StackTools | undefined = cover && mayChange
    ? {
        cover,
        first: ids[ids.length - 1] ?? "",
        onCover: (chosen) =>
          void save(
            [{ photo: chosen, field: "cover", value: 1 }],
            t("The cover photo has changed."),
            [{ photo: cover, field: "cover", value: 1 }],
          ),
        onSplit: (from) =>
          split([from], t("Split. This photo and the later ones now stand on their own.")),
      }
    : undefined;

  return (
    <main class="photos" aria-busy={busy || !found}>
      <PageHeader title={result && !cover ? t("Single photo") : t("Stack")} back={["#", t("Photos")]} />
      {found === "missing" && <p class="dim">{t("This photo does not exist any more.")}</p>}
      {result && (
        <p class="dim">
          {cover
            ? [
                t("{count} from the same moment. The timeline only shows the cover photo.", { count: count(ids.length, t("photo"), t("photos")) }),
                mayChange && t("Open a photo to make changes."),
              ]
                .filter(Boolean)
                .join(" ")
            : t("This photo does not belong to a stack.")}
        </p>
      )}
      {notice && (
        <p role="status" class="message">
          {notice.text}
          {notice.undo && (
            <button type="button" disabled={busy} onClick={notice.undo}>
              {t("Undo")}
            </button>
          )}
        </p>
      )}
      {cover && mayChange && (
        <p>
          <button
            type="button"
            disabled={busy}
            onClick={() => split(ids.slice(0, -1), t("The stack is dissolved."))}
          >
            {t("Dissolve stack")}
          </button>
        </p>
      )}
      {result && (
        <Members key={result.run} result={result} tools={tools} onOutdated={onChanged} onError={onError} />
      )}
    </main>
  );
}

/** What the full-screen view offers for the photos of a stack */
export interface StackTools {
  cover: string;
  /** The oldest photo. Splitting there would change nothing. */
  first: string;
  onCover: (photo: string) => void;
  onSplit: (photo: string) => void;
}

interface MembersProps {
  result: StackResult;
  tools: StackTools | undefined;
  onOutdated: () => Promise<void>;
  onError: (error: unknown) => void;
}

function Members({ result, tools, onOutdated, onError }: MembersProps) {
  const position = useRef(0);
  const { months, source } = useMemo(() => arrange(result), [result]);
  const library = useLibrary(result.run, source, onOutdated, onError);
  return (
    library && (
      <Timeline
        months={months}
        library={library}
        position={position}
        onProblem={onOutdated}
        stack={tools}
      />
    )
  );
}
