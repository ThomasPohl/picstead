import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Overview, type SortRequest, type Sorting, api, sortingQuery } from "./api";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { count } from "./format";
import { PageHeader } from "./page-header";
import { Dialog } from "./selection";
import { requestText, sortProblem } from "./sorting";
import { useTiles } from "./tiles-hook";

export const SORTING = "#einsortieren";
const AT_ONCE = 30;
const NO_FOLDERS: ReadonlySet<string> = new Set();

const REASONS = {
  album: "Aus einem eigenen Album",
  year: "Ordner kommt in sein Jahr",
  date: "Nach Aufnahmedatum",
  area: "Gehört in einen anderen Bereich",
} as const;
const STAYS = [
  ["event", "in Ereignisordnern"],
  ["named", "in anderen Ordnern mit Namen"],
  ["sorted", "schon im richtigen Monat"],
  ["undated", "ohne Datum"],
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
  }, [state, load]);
  const reload = useCallback(() => load().loaded, [load]);

  const targets = found?.targets.slice(0, shown) ?? [];
  const tiles = useTiles(
    found?.run,
    targets.flatMap(({ covers }) => covers),
  );
  const stays = STAYS.flatMap(([reason, text]) => {
    const photos = found?.stays[reason];
    return photos ? [`${count(photos, "Bild", "Bilder")} ${text}`] : [];
  });
  return (
    <main class="tasks sorting" aria-busy={!found && state !== undefined}>
      <PageHeader title="Einsortieren" back={["#aufgaben", "Aufgaben"]} />
      <p class="dim">
        {found && Object.keys(found.open).length > 0
          ? "Das ist eine Vorschau. Erst wenn du sie bestätigst, verschiebt der nächste Lauf die Dateien. Nichts wird überschrieben oder gelöscht."
          : "Nur eine Vorschau. Picstead verschiebt keine Dateien, solange die Konfiguration es nicht erlaubt."}
      </p>
      {found && <Requests found={found} areas={areas} onDone={reload} />}
      {found && (
        <>
          <p role="status">
            {found.photos
              ? `${count(found.photos, "Bild käme", "Bilder kämen")} in ${count(found.total, "Ordner", "Ordner")}.`
              : "Nichts zu verschieben."}
          </p>
          {stays.length > 0 && <p class="dim">Es bleiben: {stays.join(", ")}.</p>}
          {found.renamed > 0 && (
            <p class="dim">
              {count(found.renamed, "Datei bekäme", "Dateien bekämen")} eine Nummer an den Namen, weil es ihn
              dort schon gibt.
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
              Auch {count(found.outside, "vorhandenen Ereignisordner", "vorhandene Ereignisordner")} in
              Jahresordner verschieben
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
              <a class="button" href={`/api/sorting/table?${sortingQuery(years, [...released])}`} download>
                Liste aller Dateien laden
              </a>
            </p>
          )}
          {areas
            .filter(({ id }) => found.open[id]?.photos && !isWaiting(found, id))
            .map((area) => (
              <Confirm
                key={area.id}
                found={found}
                area={area}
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
        <section key={`${target.area}/${target.folder}`} class="task">
          {found && canMove(found, target) && !isWaiting(found, target.area) ? (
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
                {target.folder || "Oberster Ordner"}
              </label>
            </h2>
          ) : (
            <h2>{target.folder || "Oberster Ordner"}</h2>
          )}
          <p class="dim">
            {count(target.photos, "Bild", "Bilder")}
            {areas.length > 1 && `, ${areas.find(({ id }) => id === target.area)?.name}`}. {REASONS[target.reason]}.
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
            Bisher in {target.from.map((folder) => folder || "oberster Ordner").join(", ")}
            {target.sources > target.from.length &&
              ` und ${count(target.sources - target.from.length, "weiteren Ordner", "weiteren Ordnern")}`}
          </p>
        </section>
      ))}
      {found && shown < found.targets.length && (
        <button type="button" onClick={() => setShown(shown + AT_ONCE)}>
          Mehr anzeigen
        </button>
      )}
      {found && shown >= found.targets.length && found.total > found.targets.length && (
        <p class="dim">Weitere Ordner stehen in der Liste.</p>
      )}
    </main>
  );
}

type Target = Sorting["targets"][number];

const keyOf = (target: Target) => `${target.area}/${target.folder}`;
/** Moving files from one area to another is not possible yet. */
const canMove = (found: Sorting, target: Target) => target.area in found.open && target.reason !== "area";
const isWaiting = (found: Sorting, area: string) =>
  found.requests.some((request) => request.area === area && !request.finished);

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
      <summary>Ordner mit Namen auch einsortieren</summary>
      <p class="dim">
        Bilder in diesen Ordnern bleiben, wo sie sind, weil jemand den Namen gewählt hat. Wähle einen Ordner
        aus, dann kommen seine Bilder nach Aufnahmedatum in die Monatsordner. Das Album mit dem Namen des
        Ordners verschwindet dann.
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
              {count(photos, "Bild", "Bilder")}
              {areas.length > 1 && `, ${areas.find((known) => known.id === area)?.name}`}
            </span>
          </span>
        </label>
      ))}
      {shown < found.named.length && (
        <button type="button" onClick={() => setShown(shown + AT_ONCE)}>
          Mehr Ordner anzeigen
        </button>
      )}
    </details>
  );
}

interface ConfirmProps {
  found: Sorting;
  area: Overview["areas"][number];
  /** Whether the button has to say which area it is about */
  named: boolean;
  years: boolean;
  released: ReadonlySet<string>;
  skipped: ReadonlySet<string>;
  onDone: () => Promise<void>;
}

/** Asks once more before files move */
function Confirm({ found, area, named, years, released, skipped, onDone }: ConfirmProps) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const left = found.targets.filter(
    (target) => target.area === area.id && canMove(found, target) && skipped.has(keyOf(target)),
  );
  const { photos = 0, digest = "" } = found.open[area.id] ?? {};
  const chosen = photos - left.reduce((sum, target) => sum + target.photos, 0);

  async function sort() {
    setBusy(true);
    setProblem("");
    try {
      const skip = left.map(({ folder }) => folder);
      await api.sort({ id: randomId(), area: area.id, years, release: [...released], digest, skip });
      await onDone();
      setAsking(false);
    } catch (error) {
      setProblem(sortProblem(error));
      await onDone();
    }
    setBusy(false);
  }

  const pictures = count(chosen, "Bild", "Bilder");
  return (
    <p>
      <button type="button" class="primary" disabled={chosen <= 0} onClick={() => setAsking(true)}>
        {pictures}
        {named && ` in ${area.name}`} einsortieren
      </button>
      {asking && (
        <Dialog title="Wirklich einsortieren?" onClose={() => setAsking(false)}>
          <p>
            Der nächste Lauf verschiebt {pictures} im Bereich {area.name} in die gezeigten Ordner, auch auf
            dem Datenspeicher. Favoriten, Alben und alles andere von Hand bleibt erhalten.
          </p>
          <p class="dim">
            Bis zum Lauf kannst du den Auftrag zurückziehen, danach rückgängig machen. Ein aktuelles Backup
            ist trotzdem wichtig.
          </p>
          {problem && (
            <p role="alert" class="warning">
              {problem}
            </p>
          )}
          <p class="choices">
            <button type="button" class="primary" disabled={busy} onClick={() => void sort()}>
              Einsortieren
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
      {areas.length > 1 && <p class="dim">{areas.find(({ id }) => id === request.area)?.name}</p>}
      {!request.finished && (
        <button type="button" disabled={busy} onClick={() => void act(() => api.withdrawSorting(request.id))}>
          Zurückziehen
        </button>
      )}
      {request.canUndo && !isWaiting(found, request.area) && request.area in found.open && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void act(() => api.undoSorting(request.id, { id: randomId() }))}
        >
          Rückgängig machen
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
          <summary>Frühere Aufträge</summary>
          {older.map(entry)}
        </details>
      )}
    </>
  );
}
