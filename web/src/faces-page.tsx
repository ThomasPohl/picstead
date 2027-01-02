import { createPortal } from "preact/compat";
import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import { ApiError, api } from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { t } from "./i18n";
import { PageHeader } from "./page-header";
import { FaceTile, PersonDialog, usePeopleChange } from "./people-page";
import { EMPTY, searchAddress } from "./search";

const AT_ONCE = 300;
/** As many as the dialog shows of a group */
const SAMPLES = 9;

interface Props {
  name: string;
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** All faces of a person at once, so that wrong ones stand out and can be corrected together */
export function FacesPage({ name, state, onError }: Props) {
  const { collectionVersion } = useEdits();
  const [faces, setFaces] = useState<string[] | null>(null);
  const [problem, setProblem] = useState("");
  const [shown, setShown] = useState(AT_ONCE);
  const [wrong, setWrong] = useState<ReadonlySet<string>>(new Set());
  const [known, setKnown] = useState<string[]>([]);
  const [asking, setAsking] = useState(false);
  const { busy, change } = usePeopleChange();
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.facesOf(name).then(
      (found) => {
        if (!current) return;
        setFaces(found);
        setProblem("");
        // Another device may have corrected some of them.
        setWrong((old) => new Set(found.filter((face) => old.has(face))));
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
  }, [name, state, collectionVersion, onError]);

  function toggle(face: string) {
    const next = new Set(wrong);
    if (!next.delete(face)) next.add(face);
    setWrong(next);
  }

  function ask() {
    setAsking(true);
    // Without the list, a name can still be typed.
    api.suggestions().then(({ people }) => setKnown(people), () => {});
  }

  const chosen = [...wrong];
  const chosenText = count(chosen.length, t("face"), t("faces"));
  async function correct(right: string | null) {
    const text = right
      ? t("{faces} with {name}.", { faces: chosenText, name: right })
      : t("{faces} without {name}.", { faces: chosenText, name });
    if (await change({ faces: chosen, whole: false, name: right }, text)) {
      setWrong(new Set());
      setAsking(false);
    }
  }

  return (
    <main class="photos face-check" aria-busy={state !== undefined && !faces && !problem}>
      <PageHeader title={t("Faces of {name}", { name })} back={[searchAddress({ ...EMPTY, person: name }), name]} />
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem ||
          (faces &&
            (faces.length
              ? t("Tap all faces that are not {name}. Similar faces are next to each other.", { name })
              : t("There are no faces of {name}.", { name })))}
      </p>
      <div class="face-grid">
        {faces?.slice(0, shown).map((face, index) => (
          <button
            key={face}
            type="button"
            aria-pressed={wrong.has(face)}
            aria-label={t("Face {number}", { number: index + 1 })}
            onClick={() => toggle(face)}
          >
            <FaceTile id={face} />
          </button>
        ))}
      </div>
      {faces && shown < faces.length && (
        <p class="more">
          <button type="button" onClick={() => setShown(shown + AT_ONCE)}>
            {t("Show more")}
          </button>
        </p>
      )}
      {chosen.length > 0 &&
        createPortal(
          <div class="selection" role="toolbar" aria-label={t("Selection")}>
            <p role="status">{chosenText}</p>
            <button type="button" disabled={busy} onClick={() => void correct(null)}>
              {t("Remove name")}
            </button>
            <button type="button" disabled={busy} onClick={ask}>
              {t("Assign to another person")}
            </button>
            <button
              type="button"
              class="round"
              aria-label={t("Clear selection")}
              disabled={busy}
              onClick={() => setWrong(new Set())}
            >
              ✕
            </button>
          </div>,
          document.body,
        )}
      {asking && (
        <PersonDialog
          title={t("Who is this?")}
          faces={chosen.slice(0, SAMPLES)}
          first={[]}
          known={known.filter((other) => other !== name)}
          hint={t("The name applies only to {faces}. From the next run on, similar ones can follow.", { faces: chosenText })}
          nobody={t("No name")}
          busy={busy}
          onName={(right) => void correct(right)}
          onClose={() => setAsking(false)}
        />
      )}
    </main>
  );
}
