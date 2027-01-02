import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Overview, type SortRequest, type Sorting, api, sortingQuery } from "./api";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { count } from "./format";
import { PageHeader } from "./page-header";
import { Dialog } from "./selection";
import { WriteHelp } from "./manual";
import { requestText, sortProblem } from "./sorting";
import { useTiles } from "./tiles-hook";
import { Trips } from "./trips";
import { language, t } from "./i18n";

export const SORTING = "#sorting";
const AT_ONCE = 30;
const NO_FOLDERS: ReadonlySet<string> = new Set();

const REASONS = {
  album: t("From an own album"),
  year: t("Folder moves to its year"),
  date: t("By date taken"),
  area: t("Belongs to another area"),
} as const;
const STAYS = [
  ["event", t("in event folders")],
  ["named", t("in other folders with a name")],
  ["sorted", t("already in the right month")],
  ["undated", t("without date")],
] as const;

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index and every change of the trash */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** What sorting into folders would do. Where it is allowed, the run does it after a confirmation. */
export function SortingPage({ areas, state, onError }: Props) {
  const edits = useEdits();
  // A new album becomes a folder.
  const { collectionVersion } = edits;
  const [years, setYears] = useState(false);
  /** Folders with a name whose photos are sorted as well, by number */
  const [released, setReleased] = useState(NO_FOLDERS);
  const [found, setFound] = useState<Sorting | null>(null);
  const [shown, setShown] = useState(AT_ONCE);
  /** Targets that nobody wants, as area/folder */
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(new Set());
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  const load = useCallback(() => {
    let current = true;
    const loaded = api.sorting(years, [...released]).then(
      (answer) => {
        if (current) setFound(answer);
      },
      (error) => {
        if (current) onError(error);
      },
    );
    return { loaded, stop: () => void (current = false) };
  }, [years, released, onError]);
  useEffect(() => {
    if (state === undefined) return;
    return load().stop;
  }, [state, collectionVersion, load]);
  const reload = useCallback(() => load().loaded, [load]);

  const targets = found?.targets.slice(0, shown) ?? [];
  const tiles = useTiles(
    found?.run,
    targets.flatMap(({ covers }) => covers),
  );
  const stays = STAYS.flatMap(([reason, text]) => {
    const photos = found?.stays[reason];
    return photos ? [`${count(photos, t("photo"), t("photos"))} ${text}`] : [];
  });
  return (
    <main class="tasks sorting" aria-busy={!found && state !== undefined}>
      <PageHeader title={t("Sort into folders")} back={["#tasks", t("Tasks")]} />
      <p class="dim">
        {found && Object.keys(found.open).length > 0
          ? t("This is a preview. Only when you confirm it does the next run move the files. Nothing is overwritten or deleted.")
          : t("Only a preview. Picstead does not move files as long as the configuration does not allow it.")}
      </p>
      {found && <Requests found={found} areas={areas} onDone={reload} />}
      {found && (
        <Trips
          state={state}
          areas={new Map(areas.map(({ id, name }) => [id, name]))}
          hint={t("Save a trip or an outing as an album, then its photos get a folder of their own.")}
          onError={onError}
        />
      )}
      {found && (
        <>
          <p role="status">
            {found.photos
              ? t("{photos} to {total}.", { photos: count(found.photos, t("photo would move"), t("photos would move")), total: count(found.total, t("folder"), t("folders")) })
              : t("Nothing to move.")}
          </p>
          {stays.length > 0 && <p class="dim">{t("These stay:")} {stays.join(", ")}.</p>}
          {found.renamed > 0 && (
            <p class="dim">
              {count(found.renamed, t("file would get"), t("files would get"))} {t("a number added to the name, because the name exists there already.")}
            </p>
          )}
          {found.outside > 0 && (
            <label class="check">
              <input
                type="checkbox"
                checked={years}
                onChange={(event) => {
                  setSkipped(new Set());
                  setYears(event.currentTarget.checked);
                }}
              />
              {t("Also move {folders} into folders for years", { folders: count(found.outside, t("whole folder of one trip or event"), t("whole folders of one trip or event")) })}
            </label>
          )}
          <NamedFolders
            found={found}
            areas={areas}
            released={released}
            onChange={(next) => {
              setSkipped(new Set());
              setReleased(next);
            }}
          />
          {found.photos > 0 && (
            <p>
              <a class="button" href={`/api/sorting/table?${sortingQuery(years, [...released])}&language=${language}`} download>
                {t("Load list of all files")}
              </a>
            </p>
          )}
          {waysOf(found)
            .filter(({ area, to, photos }) => photos && !isWaiting(found, area, to))
            .map((way) => (
              <Confirm
                key={`${way.area}/${way.to}`}
                found={found}
                way={way}
                areas={areas}
                named={areas.length > 1}
                years={years}
                released={released}
                skipped={skipped}
                onDone={reload}
              />
            ))}
        </>
      )}
      {targets.map((target) => (
        <section key={keyOf(target)} class="task">
          {found && canMove(found, target) && !isWaiting(found, target.source, target.area) ? (
            <h2>
              <label class="check">
                <input
                  type="checkbox"
                  checked={!skipped.has(keyOf(target))}
                  onChange={(event) => {
                    const next = new Set(skipped);
                    if (event.currentTarget.checked) next.delete(keyOf(target));
                    else next.add(keyOf(target));
                    setSkipped(next);
                  }}
                />
                {target.folder || t("Top folder")}
              </label>
            </h2>
          ) : (
            <h2>{target.folder || t("Top folder")}</h2>
          )}
          <p class="dim">
            {count(target.photos, t("photo"), t("photos"))}
            {areas.length > 1 && `, ${areas.find(({ id }) => id === target.area)?.name}`}. {REASONS[target.reason]}.
            {target.source !== target.area &&
              ` ${t("The files are still in the area {area}.", { area: nameOf(areas, target.source) })}`}
          </p>
          <div class="covers">
            {target.covers.map((photo) => (
              <span key={photo}>
                {tiles.get(photo) && (
                  <img
                    src={tiles.get(photo)}
                    alt=""
                    style={{ transform: `rotate(${edits.get(photo).rotation}deg)` }}
                  />
                )}
              </span>
            ))}
          </div>
          <p class="dim">
            {t("So far in")} {target.from.map((folder) => folder || t("top folder")).join(", ")}
            {target.sources > target.from.length &&
              t(" and {count}", { count: count(target.sources - target.from.length, t("other folder"), t("other folders")) })}
          </p>
        </section>
      ))}
      {found && shown < found.targets.length && (
        <button type="button" onClick={() => setShown(shown + AT_ONCE)}>
          {t("Show more")}
        </button>
      )}
      {found && shown >= found.targets.length && found.total > found.targets.length && (
        <p class="dim">{t("Further folders are in the list.")}</p>
      )}
    </main>
  );
}

type Target = Sorting["targets"][number];

type Way = Sorting["between"][number];

const keyOf = (target: Target) => `${target.source}/${target.area}/${target.folder}`;
const nameOf = (areas: Overview["areas"], area: string) => areas.find(({ id }) => id === area)?.name ?? area;
/** Everything that can be confirmed: within one area, or from one to another */
const waysOf = (found: Sorting): Way[] => [
  ...Object.entries(found.open).map(([area, open]) => ({ area, to: area, ...open })),
  ...found.between,
];
const isOn = (way: Way, target: Target) => target.source === way.area && target.area === way.to;
const canMove = (found: Sorting, target: Target) => waysOf(found).some((way) => isOn(way, target));
const isWaiting = (found: Sorting, ...areas: string[]) =>
  found.requests.some(({ area, to, finished }) => !finished && (areas.includes(area) || areas.includes(to)));

interface NamedProps {
  found: Sorting;
  areas: Overview["areas"];
  released: ReadonlySet<string>;
  onChange: (released: ReadonlySet<string>) => void;
}

/** Somebody chose the names of these folders, so their photos only move if that is wanted. */
function NamedFolders({ found, areas, released, onChange }: NamedProps) {
  const [shown, setShown] = useState(AT_ONCE);
  if (!found.named.length) return null;
  return (
    <details class="named-folders">
      <summary>{t("Also sort folders with a name")}</summary>
      <p class="dim">
        {t("Photos in these folders stay where they are because somebody chose the name. Choose a folder to move its photos into folders for months, by date taken. The album with the name of the folder disappears then.")}
      </p>
      {found.named.slice(0, shown).map(({ id, area, folder, photos }) => (
        <label key={id} class="check">
          <input
            type="checkbox"
            checked={released.has(id)}
            onChange={(event) => {
              const next = new Set(released);
              if (event.currentTarget.checked) next.add(id);
              else next.delete(id);
              onChange(next);
            }}
          />
          <span>
            {folder}{" "}
            <span class="dim">
              {count(photos, t("photo"), t("photos"))}
              {areas.length > 1 && `, ${areas.find((known) => known.id === area)?.name}`}
            </span>
          </span>
        </label>
      ))}
      {shown < found.named.length && (
        <button type="button" onClick={() => setShown(shown + AT_ONCE)}>
          {t("Show more folders")}
        </button>
      )}
    </details>
  );
}

interface ConfirmProps {
  found: Sorting;
  way: Way;
  areas: Overview["areas"];
  /** Whether the button has to say which area it is about */
  named: boolean;
  years: boolean;
  released: ReadonlySet<string>;
  skipped: ReadonlySet<string>;
  onDone: () => Promise<void>;
}

/** Asks once more before files move */
function Confirm({ found, way, areas, named, years, released, skipped, onDone }: ConfirmProps) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const left = found.targets.filter(
    (target) => isOn(way, target) && skipped.has(keyOf(target)),
  );
  const { photos, digest } = way;
  const chosen = photos - left.reduce((sum, target) => sum + target.photos, 0);

  async function sort() {
    setBusy(true);
    setProblem("");
    try {
      const skip = left.map(({ folder }) => folder);
      await api.sort({ id: randomId(), area: way.area, to: way.to, years, release: [...released], digest, skip });
      await onDone();
      setAsking(false);
    } catch (error) {
      setProblem(sortProblem(error));
      await onDone();
    }
    setBusy(false);
  }

  const pictures = count(chosen, t("photo"), t("photos"));
  const area = nameOf(areas, way.area);
  const to = nameOf(areas, way.to);
  const between = way.area !== way.to;
  return (
    <p>
      <button type="button" class="primary" disabled={chosen <= 0} onClick={() => setAsking(true)}>
        {between
          ? t("Move the files of {photos} from {area} to {to}", { photos: pictures, area, to })
          : named
            ? t("Sort {photos} in {area} into folders", { photos: pictures, area })
            : t("Sort {photos} into folders", { photos: pictures })}
      </button>
      {asking && (
        <Dialog title={between ? t("Really move files to another area?") : t("Really sort into folders?")} onClose={() => setAsking(false)}>
          <p>
            {between
              ? t("These photos already belong to {to} in the app. The next run also moves the files of {photos} there on the storage. In the folders of {area}, they are gone then. Favorites, albums and everything else made by hand are kept.", { photos: pictures, area, to })
              : t("The next run moves {photos} in the area {area} into the folders shown, also on the storage. Favorites, albums and everything else made by hand are kept.", { photos: pictures, area })}
          </p>
          <p class="dim">
            {t("Until the run you can withdraw the request, after that you can undo it. A recent backup is still important.")}
          </p>
          {problem && (
            <p role="alert" class="warning">
              {problem}
            </p>
          )}
          <p class="choices">
            <button type="button" class="primary" disabled={busy} onClick={() => void sort()}>
              {between ? t("Move files") : t("Sort into folders")}
            </button>
          </p>
        </Dialog>
      )}
    </p>
  );
}

/** What people asked for, and what became of it */
function Requests({ found, areas, onDone }: { found: Sorting; areas: Overview["areas"]; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    await action().catch((error) => setProblem(sortProblem(error)));
    await onDone();
    setBusy(false);
  }

  const entry = (request: SortRequest) => (
    <section key={request.id} class="task">
      {requestText(request).map((text, index) => (
        <p key={text} class={index ? "warning" : undefined}>
          {text}
        </p>
      ))}
      <WriteHelp blocked={request.finished ? null : request.blocked} />
      {request.area !== request.to ? (
        <p class="dim">
          {t("From {area} to {to}", { area: nameOf(areas, request.area), to: nameOf(areas, request.to) })}
        </p>
      ) : (
        areas.length > 1 && <p class="dim">{nameOf(areas, request.area)}</p>
      )}
      {!request.finished && (
        <button type="button" disabled={busy} onClick={() => void act(() => api.withdrawSorting(request.id))}>
          {t("Withdraw")}
        </button>
      )}
      {request.canUndo && !isWaiting(found, request.area, request.to) && request.area in found.open && request.to in found.open && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void act(() => api.undoSorting(request.id, { id: randomId() }))}
        >
          {t("Undo move")}
        </button>
      )}
    </section>
  );

  const [latest, ...older] = found.requests;
  return (
    <>
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      {latest && entry(latest)}
      {older.length > 0 && (
        <details>
          <summary>{t("Earlier requests")}</summary>
          {older.map(entry)}
        </details>
      )}
    </>
  );
}
