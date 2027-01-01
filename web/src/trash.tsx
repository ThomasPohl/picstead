import { useCallback, useEffect, useState } from "preact/hooks";
import { type Overview, type Trash, type TrashRequest, api } from "./api";
import { randomId } from "./edits";
import { count, fileSize } from "./format";
import { Dialog } from "./selection";
import { lastText, trashProblem, trashText } from "./trash-text";

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index and every change of the trash */
  state: string | undefined;
  /** Number of photos in the trash */
  total: number;
}

/** Deletes files for good, where the configuration allows that. */
export function EmptyTrash({ areas, state, total }: Props) {
  const [trash, setTrash] = useState<Trash | null>(null);
  const [asking, setAsking] = useState<Overview["areas"][number] | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const load = useCallback(
    () => api.trash().then(setTrash, (error) => setProblem(trashProblem(error))),
    [],
  );
  useEffect(() => {
    if (state !== undefined) void load();
  }, [state, load]);
  if (!trash) return problem ? <p class="warning">{problem}</p> : null;

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await action();
      setAsking(null);
    } catch (error) {
      setProblem(trashProblem(error));
    }
    await load();
    setBusy(false);
  }

  const waiting = (area: string) => trash.requests.some((entry) => entry.area === area && !entry.finished);
  const name = (area: string) => (areas.length > 1 ? areas.find(({ id }) => id === area)?.name : undefined);
  const entry = (request: TrashRequest) => (
    <section key={request.id} class="task">
      {trashText(request).map((text, index) => (
        <p key={text} class={index ? "warning" : undefined}>
          {text}
        </p>
      ))}
      {name(request.area) && <p class="dim">{name(request.area)}</p>}
      {!request.finished && (
        <button type="button" disabled={busy} onClick={() => void act(() => api.keepTrash(request.id))}>
          Zurückziehen
        </button>
      )}
    </section>
  );
  const open = areas.filter(({ id }) => id in trash.open);
  const [latest, ...older] = trash.requests;
  const chosen = asking && trash.open[asking.id];
  return (
    <>
      {total > 0 && !open.length && (
        <p class="dim">Endgültig löschen geht erst, wenn die Konfiguration es für einen Bereich erlaubt.</p>
      )}
      {problem && !asking && (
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
      {open.map((area) => {
        const { photos = 0, later = 0 } = trash.open[area.id] ?? {};
        if (waiting(area.id) || photos + later === 0) return null;
        return (
          <div key={area.id}>
            {photos > 0 && (
              <p>
                <button type="button" class="danger" disabled={busy} onClick={() => setAsking(area)}>
                  {count(photos, "Bild", "Bilder")}
                  {name(area.id) && ` in ${area.name}`} endgültig löschen
                </button>
              </p>
            )}
            {later > 0 && (
              <p class="dim">
                {count(later, "Bild liegt", "Bilder liegen")}
                {name(area.id) && ` in ${area.name}`} noch keine {trash.days} Tage im Papierkorb. Vorher
                lassen sie sich nicht löschen.
              </p>
            )}
          </div>
        );
      })}
      {asking && chosen && (
        <Dialog title="Endgültig löschen?" onClose={() => setAsking(null)}>
          <p>
            Der nächste Lauf löscht {count(chosen.photos, "Bild", "Bilder")} ({fileSize(chosen.size)}) im
            Bereich {asking.name} vom Datenspeicher.{" "}
            <b>Das lässt sich nicht rückgängig machen, nur aus einem Backup zurückholen.</b>
          </p>
          <p>{lastText(chosen.photos, chosen.last)}</p>
          <p class="dim">Bis zum Lauf kannst du den Auftrag zurückziehen oder einzelne Bilder zurückholen.</p>
          {problem && (
            <p role="alert" class="warning">
              {problem}
            </p>
          )}
          <p class="choices">
            <button type="button" disabled={busy} onClick={() => setAsking(null)}>
              Abbrechen
            </button>
            <button
              type="button"
              class="danger"
              disabled={busy || !chosen.photos}
              onClick={() =>
                void act(() => api.emptyTrash({ id: randomId(), area: asking.id, digest: chosen.digest }))
              }
            >
              Endgültig löschen
            </button>
          </p>
        </Dialog>
      )}
    </>
  );
}
