import { useCallback, useEffect, useState } from "preact/hooks";
import { type Overview, type Trash, type TrashRequest, api } from "./api";
import { randomId } from "./edits";
import { count, fileSize } from "./format";
import { Dialog } from "./selection";
import { WriteHelp } from "./manual";
import { lastText, trashProblem, trashText } from "./trash-text";
import { t } from "./i18n";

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
  const inArea = (number: number, { id, name: area }: Overview["areas"][number]) => {
    const photos = count(number, t("photo"), t("photos"));
    return name(id) ? t("{photos} in {area}", { photos, area }) : photos;
  };
  const entry = (request: TrashRequest) => (
    <section key={request.id} class="task">
      {trashText(request).map((text, index) => (
        <p key={text} class={index ? "warning" : undefined}>
          {text}
        </p>
      ))}
      <WriteHelp blocked={request.finished ? null : request.blocked} />
      {name(request.area) && <p class="dim">{name(request.area)}</p>}
      {!request.finished && (
        <button type="button" disabled={busy} onClick={() => void act(() => api.keepTrash(request.id))}>
          {t("Withdraw")}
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
        <p class="dim">{t("Deleting for good only works once the configuration allows it for an area.")}</p>
      )}
      {problem && !asking && (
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
      {open.map((area) => {
        const { photos = 0, later = 0 } = trash.open[area.id] ?? {};
        if (waiting(area.id) || photos + later === 0) return null;
        return (
          <div key={area.id}>
            {photos > 0 && (
              <p>
                <button type="button" class="danger" disabled={busy} onClick={() => setAsking(area)}>
                  {t("Delete {photos} for good", { photos: inArea(photos, area) })}
                </button>
              </p>
            )}
            {later > 0 && (
              <p class="dim">
                {t("Not in the trash for {days} days yet, so they cannot be deleted: {photos}.", { days: trash.days, photos: inArea(later, area) })}
              </p>
            )}
          </div>
        );
      })}
      {asking && chosen && (
        <Dialog title={t("Delete for good?")} onClose={() => setAsking(null)}>
          <p>
            {t("The next run deletes {photos} ({size}) in the area {area} from the storage.", { photos: count(chosen.photos, t("photo"), t("photos")), size: fileSize(chosen.size), area: asking.name })}{" "}
            <b>{t("This cannot be undone, only restored from a backup.")}</b>
          </p>
          <p>{lastText(chosen.photos, chosen.last)}</p>
          <p class="dim">{t("Until the run you can withdraw the request or restore single photos.")}</p>
          {problem && (
            <p role="alert" class="warning">
              {problem}
            </p>
          )}
          <p class="choices">
            <button type="button" disabled={busy} onClick={() => setAsking(null)}>
              {t("Cancel")}
            </button>
            <button
              type="button"
              class="danger"
              disabled={busy || !chosen.photos}
              onClick={() =>
                void act(() => api.emptyTrash({ id: randomId(), area: asking.id, digest: chosen.digest }))
              }
            >
              {t("Delete for good")}
            </button>
          </p>
        </Dialog>
      )}
    </>
  );
}
