import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { ApiError, type Cleanup, type Overview, api } from "./api";
import { TRASH } from "./cleanup";
import { useEdits } from "./edits-hook";
import { count, runSummary } from "./format";
import { GapsList } from "./gaps";
import { IMPORT } from "./import-text";
import { AccountLink, PageHeader } from "./page-header";
import { SORTING } from "./sorting-page";
import { tasksIn } from "./tasks";
import { useTiles } from "./tiles-hook";
import { t } from "./i18n";

/** The timeline comes first, so the number at the navigation waits this long. */
const DELAY = 1500;

/** Lives in the home page, because the navigation shows how much there is to do. */
export function useCleanup(run: string | undefined, hurry: boolean, onError: (error: unknown) => void) {
  const [found, setFound] = useState<Cleanup | null>(null);
  const [failed, setFailed] = useState(false);
  const counted = useRef<string | undefined>(undefined);
  useEffect(() => {
    // Elsewhere one count for each run is enough. The query is not cheap on a small computer.
    if (run === undefined || (!hurry && counted.current === run)) return;
    let current = true;
    const load = () =>
      api.cleanup().then(
        (loaded) => {
          if (!current) return;
          counted.current = run;
          setFound(loaded);
          setFailed(false);
        },
        (error) => {
          if (!current) return;
          if (error instanceof ApiError && error.status === 401) onError(error);
          else setFailed(true);
        },
      );
    const timer = setTimeout(() => void load(), hurry ? 0 : DELAY);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [run, hurry, onError]);
  return { found, failed };
}

interface Props {
  overview: Overview;
  cleanup: ReturnType<typeof useCleanup>;
}

/** One place for everything that waits for a decision */
export function TasksPage({ overview, cleanup: { found, failed } }: Props) {
  const edits = useEdits();
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  const tasks = found ? tasksIn(found, overview.deletes) : [];
  const tiles = useTiles(
    found?.run,
    tasks.flatMap(({ photos }) => photos),
  );
  return (
    <main class="tasks" aria-busy={!found && !failed && overview.run !== null}>
      <PageHeader title={t("Tasks")}>
        <AccountLink user={overview.user} />
      </PageHeader>
      <p class={overview.run?.state === "failed" ? "warning" : "dim"}>{runSummary(overview.run)}</p>
      <p role="status" class={failed && !found ? "warning" : undefined}>
        {found
          ? !tasks.length && t("Nothing to decide.")
          : failed && t("The tasks cannot be loaded at the moment.")}
      </p>
      {tasks.map((task) => (
        <section key={task.address} class="task">
          <h2>{task.title}</h2>
          <p class="dim">{task.detail}</p>
          {task.photos.length > 0 && (
            <div class="covers">
              {task.photos.map((photo) => (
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
          )}
          <a class="button primary" href={task.address}>
            {task.action}
            <span class="hidden">: {task.title}</span>
          </a>
        </section>
      ))}
      <GapsList areas={overview.areas} state={overview.run?.id} />
      <section>
        <h2>{t("Folders")}</h2>
        <p class="dim">{t("You see a preview first. Nothing is moved until you confirm it.")}</p>
        <p>
          <a class="button" href={SORTING}>
            {t("Sort photos into folders")}
          </a>
        </p>
      </section>
      {overview.imports && !found?.imports && (
        <section>
          <h2>{t("Import")}</h2>
          <p class="dim">{t("Import photos from Google Photos or iCloud.")}</p>
          <p>
            <a class="button" href={IMPORT}>
              {t("View import")}
            </a>
          </p>
        </section>
      )}
      {overview.deletes && (
        <section>
          <h2>{t("Trash")}</h2>
          <p>
            <a class="button" href={TRASH}>
              {t("View {what}", { what: found ? count(found.trash.total, t("photo"), t("photos")) : t("Trash") })}
            </a>
          </p>
        </section>
      )}
    </main>
  );
}
