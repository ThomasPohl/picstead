import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Overview, type Sorting, api } from "./api";
import { useEdits } from "./edits-hook";
import { count } from "./format";
import { PageHeader } from "./page-header";
import { useTiles } from "./tiles-hook";

export const SORTING = "#einsortieren";
const AT_ONCE = 30;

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

/** What sorting into folders would do. Nothing can be moved here. */
export function SortingPage({ areas, state, onError }: Props) {
  const edits = useEdits();
  const [years, setYears] = useState(false);
  const [found, setFound] = useState<Sorting | null>(null);
  const [shown, setShown] = useState(AT_ONCE);
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.sorting(years).then(
      (loaded) => current && setFound(loaded),
      (error) => current && onError(error),
    );
    return () => {
      current = false;
    };
  }, [state, years, onError]);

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
        Nur eine Vorschau. Picstead verschiebt noch keine Dateien.
      </p>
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
                onChange={(event) => setYears(event.currentTarget.checked)}
              />
              Auch {count(found.outside, "vorhandenen Ereignisordner", "vorhandene Ereignisordner")} in
              Jahresordner verschieben
            </label>
          )}
          {found.photos > 0 && (
            <p>
              <a class="button" href={`/api/sorting/table?years=${years}`} download>
                Liste aller Dateien laden
              </a>
            </p>
          )}
        </>
      )}
      {targets.map((target) => (
        <section key={`${target.area}/${target.folder}`} class="task">
          <h2>{target.folder || "Oberster Ordner"}</h2>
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
