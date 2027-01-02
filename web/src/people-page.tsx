import { createPortal } from "preact/compat";
import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import { ApiError, type FaceGroup, type PeopleResult, api, faceUrl } from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText, number } from "./format";
import { useNotify } from "./notify";
import { EMPTY, searchAddress } from "./search";
import { Dialog, NameForm } from "./selection";
import { PageHeader } from "./page-header";

export const PEOPLE = "#personen";
/** Where the page was when a person was opened, for the way back */
let position = 0;

interface Props {
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** Everybody with a name, and groups of similar faces that wait for one */
export function PeoplePage({ state, onError }: Props) {
  const edits = useEdits();
  const { collectionVersion } = edits;
  const [found, setFound] = useState<PeopleResult | null>(null);
  const [problem, setProblem] = useState("");
  const [asking, setAsking] = useState<FaceGroup | null>(null);
  const { busy, change } = usePeopleChange();

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.people().then(
      (loaded) => current && setFound(loaded),
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      },
    );
    return () => {
      current = false;
    };
  }, [state, collectionVersion, onError]);

  const loaded = found !== null;
  useLayoutEffect(() => {
    window.scrollTo(0, loaded ? position : 0);
    if (loaded) position = 0;
  }, [loaded]);

  async function name(group: FaceGroup, name: string | null) {
    const text = name
      ? `${count(group.photos, "Aufnahme", "Aufnahmen")} mit ${name}.`
      : "Diese Gruppe erscheint nicht mehr.";
    if (await change({ faces: group.faces, whole: true, name }, text)) setAsking(null);
  }

  const people = found?.people ?? [];
  const groups = found?.groups ?? [];
  return (
    <main class="photos albums people" aria-busy={state !== undefined && !loaded && !problem}>
      <PageHeader title="Personen" back={["#sammlungen", "Sammlungen"]} />
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (loaded && !people.length && !groups.length && nobody(found))}
      </p>
      {people.length > 0 && (
        <section>
          <ul>
            {people.map((person) => (
              <li key={person.name}>
                <a
                  href={searchAddress({ ...EMPTY, person: person.name })}
                  onClick={() => {
                    position = window.scrollY;
                  }}
                >
                  <FaceTile id={person.face} />
                  {person.name}
                  <small class="dim">{number.format(person.photos)}</small>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
      {groups.length > 0 && (
        <section>
          <h2>Wer ist das?</h2>
          <p class="dim">
            Gib einer Person einen Namen, dann findest du ihre Bilder. Trägt schon jemand diesen
            Namen, kommen die Bilder dazu.
            {found &&
              found.total > groups.length &&
              ` ${number.format(found.total - groups.length)} kleinere Gruppen folgen danach.`}
          </p>
          <ul>
            {groups.map((group) => (
              <li key={group.faces[0]}>
                <button type="button" onClick={() => setAsking(group)}>
                  <FaceTile id={group.faces[0] ?? ""} />
                  Name?
                  <small class="dim">{number.format(group.photos)}</small>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {asking && (
        <PersonDialog
          title="Wer ist das?"
          faces={asking.faces}
          first={asking.similar}
          known={people.map((person) => person.name)}
          hint={`Der Name gilt für ${count(asking.photos, "Aufnahme", "Aufnahmen")}. Einzelne Fehler kannst du danach berichtigen.`}
          nobody="Nicht mehr fragen"
          busy={busy}
          onName={(chosen) => void name(asking, chosen)}
          onClose={() => setAsking(null)}
        />
      )}
    </main>
  );
}

function nobody({ enabled }: PeopleResult): string {
  return enabled
    ? "Noch keine Personen. Sie erscheinen nach dem nächsten Lauf, sobald ein Gesicht auf mehreren Bildern ist."
    : "Die Suche nach Personen ist ausgeschaltet.";
}

/** Saves a change and offers to take it back. Resolves to whether it worked. */
export function usePeopleChange() {
  const edits = useEdits();
  const notify = useNotify();
  const [busy, setBusy] = useState(false);

  async function change(
    how: Parameters<typeof edits.changePeople>[0],
    text: string,
    /** Called after the change and after its undo. Without it, open pages load again. */
    refresh = () => edits.collectionsChanged(),
  ): Promise<boolean> {
    setBusy(true);
    try {
      const undo = await edits.changePeople(how);
      refresh();
      const failed = (error: unknown) => notify({ text: errorText(error) });
      notify({ text, undo: () => void undo().then(refresh, failed) });
      return true;
    } catch (error) {
      notify({ text: errorText(error) });
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, change };
}

export function FaceTile({ id }: { id: string }) {
  return (
    <span class="face">
      <img src={faceUrl(id)} alt="" loading="lazy" decoding="async" />
    </span>
  );
}

interface DialogProps {
  title: string;
  faces: string[];
  /** Names that fit best */
  first: string[];
  known: string[];
  hint: string;
  /** Label of the button for "nobody to remember" */
  nobody: string;
  busy: boolean;
  onName: (name: string | null) => void;
  onClose: () => void;
}

export function PersonDialog(props: DialogProps) {
  const { title, faces, first, known, hint, nobody, busy, onName, onClose } = props;
  const others = known.filter((name) => !first.includes(name));
  return createPortal(
    <Dialog title={title} onClose={onClose}>
      <div class="faces">
        {faces.map((id) => (
          <FaceTile key={id} id={id} />
        ))}
      </div>
      <NameForm label="Name" action="Speichern" longest={50} busy={busy} focus onSubmit={onName} />
      <p class="dim">{hint}</p>
      {first.length > 0 && <Names title="Vielleicht" names={first} busy={busy} onName={onName} />}
      {others.length > 0 && <Names title="Bekannt" names={others} busy={busy} onName={onName} />}
      <p class="choices">
        <button type="button" disabled={busy} onClick={() => onName(null)}>
          {nobody}
        </button>
      </p>
    </Dialog>,
    document.body,
  );
}

interface NamesProps {
  title: string;
  names: string[];
  busy: boolean;
  onName: (name: string) => void;
}

function Names({ title, names, busy, onName }: NamesProps) {
  return (
    <>
      <h3>{title}</h3>
      <p class="choices">
        {names.map((name) => (
          <button key={name} type="button" disabled={busy} onClick={() => onName(name)}>
            {name}
          </button>
        ))}
      </p>
    </>
  );
}

/** Rename, for the page of a person. An existing name joins both. */
export function PersonTools({ name }: { name: string }) {
  const { busy, change } = usePeopleChange();
  const [renaming, setRenaming] = useState(false);

  async function rename(next: string) {
    if (await change({ person: name, name: next }, `${name} heißt jetzt ${next}.`)) {
      location.replace(searchAddress({ ...EMPTY, person: next }));
    }
  }

  return (
    <p class="choices">
      <a class="button" href={PEOPLE}>
        Alle Personen
      </a>
      <button type="button" disabled={busy} onClick={() => setRenaming(true)}>
        Umbenennen
      </button>
      {renaming && (
        <Dialog title="Person umbenennen" onClose={() => setRenaming(false)}>
          <NameForm
            label="Name"
            action="Speichern"
            name={name}
            longest={50}
            busy={busy}
            focus
            onSubmit={(next) => void rename(next)}
          />
          <p class="dim">Gibt es den Namen schon, werden beide zu einer Person.</p>
        </Dialog>
      )}
    </p>
  );
}
