import { createPortal } from "preact/compat";
import { useContext, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { ApiError, type FaceGroup, type PeopleResult, api, faceUrl } from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText, number } from "./format";
import { useNotify } from "./notify";
import { MayChange } from "./rights";
import { EMPTY, searchAddress } from "./search";
import { Dialog, NameForm } from "./selection";
import { PageHeader } from "./page-header";
import { t } from "./i18n";

export const PEOPLE = "#people";
const FACES = `${PEOPLE}?name=`;

/** The page with all faces of a person */
export const facesAddress = (name: string) => FACES + encodeURIComponent(name);

/** The person whose faces an address shows */
export function facesIn(page: string): string | null {
  if (!page.startsWith(FACES)) return null;
  try {
    return decodeURIComponent(page.slice(FACES.length)) || null;
  } catch {
    return null;
  }
}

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
      ? t("{photos} with {name}.", { photos: count(group.photos, t("item"), t("items")), name })
      : t("This group will not appear any more.");
    if (await change({ faces: group.faces, whole: true, name }, text)) setAsking(null);
  }

  const people = found?.people ?? [];
  const mayChange = useContext(MayChange);
  const groups = (mayChange && found?.groups) || [];
  return (
    <main class="photos albums people" aria-busy={state !== undefined && !loaded && !problem}>
      <PageHeader title={t("People")} back={["#collections", t("Collections")]} />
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
          <h2>{t("Who is this?")}</h2>
          <p class="dim">
            {t("Give a person a name, then you can find their photos. If somebody has this name already, the photos are added.")}
            {found &&
              found.total > groups.length &&
              t(" {number} smaller groups follow afterwards.", { number: number.format(found.total - groups.length) })}
          </p>
          <ul>
            {groups.map((group) => (
              <li key={group.faces[0]}>
                <button type="button" onClick={() => setAsking(group)}>
                  <FaceTile id={group.faces[0] ?? ""} />
                  {t("Name?")}
                  <small class="dim">{number.format(group.photos)}</small>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {asking && (
        <PersonDialog
          title={t("Who is this?")}
          faces={asking.faces}
          first={asking.similar}
          known={people.map((person) => person.name)}
          hint={t("The name applies to {photos}. You can correct single mistakes afterwards.", { photos: count(asking.photos, t("item"), t("items")) })}
          nobody={t("Do not ask any more")}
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
    ? t("No people yet. They appear after the next run, as soon as a face is in several photos.")
    : t("The search for people is switched off.");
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
      <NameForm label={t("Name")} action={t("Save")} longest={50} busy={busy} focus onSubmit={onName} />
      <p class="dim">{hint}</p>
      {first.length > 0 && <Names title={t("Maybe")} names={first} busy={busy} onName={onName} />}
      {others.length > 0 && <Names title={t("Known")} names={others} busy={busy} onName={onName} />}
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
  const mayChange = useContext(MayChange);
  const { busy, change } = usePeopleChange();
  const [renaming, setRenaming] = useState(false);

  async function rename(next: string) {
    if (await change({ person: name, name: next }, t("{name} is now called {next}.", { name, next }))) {
      location.replace(searchAddress({ ...EMPTY, person: next }));
    }
  }

  return (
    <p class="choices">
      <a class="button" href={PEOPLE}>
        {t("All people")}
      </a>
      {mayChange && (
        <>
          <a class="button" href={facesAddress(name)}>
            {t("Check faces")}
          </a>
          <button type="button" disabled={busy} onClick={() => setRenaming(true)}>
            {t("Rename")}
          </button>
        </>
      )}
      {renaming && (
        <Dialog title={t("Rename person")} onClose={() => setRenaming(false)}>
          <NameForm
            label={t("Name")}
            action={t("Save")}
            name={name}
            longest={50}
            busy={busy}
            focus
            onSubmit={(next) => void rename(next)}
          />
          <p class="dim">{t("If the name exists already, both become one person.")}</p>
        </Dialog>
      )}
    </p>
  );
}
