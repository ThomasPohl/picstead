import type { RefObject } from "preact";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { ProgramAccess } from "./access";
import { ADMIN, AdminPage, OwnPassword } from "./admin-page";
import { ALBUMS, AlbumsPage } from "./albums-page";
import { AreasContext } from "./area-dialog";
import { MayChange, MayDelete } from "./rights";
import { ApiError, api, type Device, type Overview } from "./api";
import { themeOf } from "./collage";
import { CollagePage, HiddenThemes } from "./collage-page";
import { CLEANUP, CleanupPage, TRASH } from "./cleanup";
import { CollectingProvider } from "./collecting-hook";
import { CollectionsPage } from "./collections-page";
import { backupSummary, copySummary, dateTime, deviceName, errorText, mediaSummary, runSummary, warnings } from "./format";
import { DATE_CONFLICTS } from "./date-conflicts";
import { DateConflictsPage } from "./date-conflicts-page";
import { Edits } from "./edits";
import { EditsContext } from "./edits-hook";
import { useLibrary } from "./library-hook";
import { MapPage, isMap } from "./map-page";
import { Memories, useMemories } from "./memories";
import { METERS, MetersPage } from "./meters-page";
import { ImportPage } from "./import-page";
import { IMPORT } from "./import-text";
import { SORTING, SortingPage } from "./sorting-page";
import { COLLECTIONS, Navigation, TASKS } from "./navigation";
import { NotificationSettings } from "./notifications";
import { Notices } from "./notify";
import { ACCOUNT, AccountLink, PageHeader } from "./page-header";
import { CAMERAS, CamerasPage } from "./cameras-page";
import { PLACES, PlacesPage } from "./places-page";
import { FacesPage } from "./faces-page";
import { PEOPLE, PeoplePage, facesIn } from "./people-page";
import { ReviewPage, reviewOf } from "./review-page";
import { criteriaOf } from "./search";
import { Search } from "./search-page";
import { StackPage, stackOf } from "./stack-page";
import { tasksIn } from "./tasks";
import { TasksPage, useCleanup } from "./tasks-page";
import { SharedLinks } from "./share-link";
import { Timeline } from "./timeline";
import { YEARBOOK, YearbookPage } from "./yearbook-page";
import { t } from "./i18n";
import { ExpertChoice } from "./raw-data";
import { LanguageChoice } from "./language";

/** After this time in the background, the app looks for new photos. */
const REFRESH_AFTER = 5 * 60 * 1000;
/** Without a connection, it tries again after this time. */
const RETRY_AFTER = 20 * 1000;

type State =
  | { view: "loading" }
  | { view: "signed-out" }
  | { view: "error"; message: string }
  | { view: "ready"; overview: Overview };

export function App() {
  const [state, setState] = useState<State>({ view: "loading" });

  /** Without a valid session every request ends at the sign-in form. */
  const fail = useCallback((error: unknown) => {
    const signedOut = error instanceof ApiError && error.status === 401;
    setState(signedOut ? { view: "signed-out" } : { view: "error", message: errorText(error) });
  }, []);

  const load = useCallback(async () => {
    try {
      setState({ view: "ready", overview: await api.overview() });
    } catch (error) {
      fail(error);
    }
  }, [fail]);

  useEffect(() => void load(), [load]);

  /** Looks for a new index without disturbing anyone if that fails. */
  const refresh = useCallback(async () => {
    try {
      const overview = await api.overview();
      setState((old) => {
        if (old.view !== "ready") return { view: "ready", overview };
        // With the same index, the timeline does not have to be laid out again.
        const { months, run } = old.overview;
        const next = run?.id === overview.run?.id ? { ...overview, months } : overview;
        return JSON.stringify(next) === JSON.stringify(old.overview) ? old : { view: "ready", overview: next };
      });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) fail(error);
    }
  }, [fail]);

  switch (state.view) {
    case "loading":
      return <main aria-busy="true" />;
    case "signed-out":
      return <SignIn onDone={load} />;
    case "error":
      return (
        <main class="narrow">
          <p role="alert">{state.message}</p>
          <button type="button" class="primary" onClick={load}>
            {t("Try again")}
          </button>
        </main>
      );
    case "ready":
      return <Home overview={state.overview} onRefresh={refresh} onError={fail} />;
  }
}

function SignIn({ onDone }: { onDone: () => Promise<void> }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    const data = new FormData(event.currentTarget as HTMLFormElement);
    setBusy(true);
    setError("");
    try {
      await api.signIn(String(data.get("name")), String(data.get("password")));
      await onDone();
    } catch (reason) {
      setError(errorText(reason));
      setBusy(false);
    }
  }

  return (
    <main class="narrow">
      <img src="/icon.svg" alt="" width="72" height="72" style={{ borderRadius: 16 }} />
      <h1>Picstead</h1>
      <form onSubmit={submit}>
        <label>
          {t("Name")}
          <input name="name" autocomplete="username" autocapitalize="none" required />
        </label>
        <label>
          {t("Password")}
          <input name="password" type="password" autocomplete="current-password" required />
        </label>
        <p role="alert" class="warning">
          {error}
        </p>
        <button type="submit" class="primary" disabled={busy}>
          {t("Sign in")}
        </button>
      </form>
      <LanguageChoice />
    </main>
  );
}

interface HomeProps {
  overview: Overview;
  onRefresh: () => Promise<void>;
  onError: (error: unknown) => void;
}

function Home({ overview, onRefresh, onError }: HomeProps) {
  const [page, setPage] = useState(location.hash);
  const position = useRef(0);
  const [edits] = useState(() => new Edits());
  const run = overview.run?.id;

  // Another device may have changed something while this one was in the background.
  useEffect(() => {
    const load = () => {
      if (document.hidden) return;
      edits.load().catch((error) => {
        if (error instanceof ApiError && error.status === 401) onError(error);
      });
    };
    load();
    document.addEventListener("visibilitychange", load);
    return () => document.removeEventListener("visibilitychange", load);
  }, [edits, run, onError]);

  useEffect(() => {
    history.scrollRestoration = "manual"; // the timeline restores its position itself
    const update = () => setPage(location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  useEffect(() => {
    let hidden = 0;
    const update = () => {
      if (document.hidden) hidden = Date.now();
      else if (hidden && Date.now() - hidden > REFRESH_AFTER) void onRefresh();
    };
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, [onRefresh]);

  const offline = overview.stored !== null;
  useEffect(() => {
    if (!offline) return;
    const timer = setInterval(() => void onRefresh(), RETRY_AFTER);
    const update = () => void onRefresh();
    window.addEventListener("online", update);
    return () => {
      clearInterval(timer);
      window.removeEventListener("online", update);
    };
  }, [offline, onRefresh]);

  const memories = useMemories(run, onError);
  const cleanup = useCleanup(run, page === TASKS, onError);
  const stack = stackOf(page);
  const review = reviewOf(page);
  const theme = themeOf(page);
  const person = facesIn(page);
  return (
    <EditsContext.Provider value={edits}>
      <AreasContext.Provider value={overview.areas}>
      <MayChange.Provider value={overview.edits}>
      <MayDelete.Provider value={overview.deletes}>
      <Navigation page={page || "#"} overview={overview} waiting={cleanup.found ? tasksIn(cleanup.found, overview.deletes).length : 0} />
      <Notices>
      <CollectingProvider run={run} onChanged={() => void onRefresh()}>
      {page === ACCOUNT ? (
        <Account overview={overview} onRefresh={onRefresh} onError={onError} />
      ) : page === ADMIN && overview.admin ? (
        <AdminPage user={overview.user} onChanged={onRefresh} onError={onError} />
      ) : page === COLLECTIONS ? (
        <CollectionsPage overview={overview} onError={onError} />
      ) : overview.edits && page === TASKS ? (
        <TasksPage overview={overview} cleanup={cleanup} />
      ) : overview.deletes && (page === CLEANUP || page === TRASH) ? (
        <CleanupPage areas={overview.areas} state={run} atTrash={page === TRASH} onChanged={onRefresh} onError={onError} />
      ) : overview.edits && page === DATE_CONFLICTS ? (
        <DateConflictsPage areas={overview.areas} state={run} onChanged={onRefresh} onError={onError} />
      ) : overview.edits && page === SORTING ? (
        <SortingPage areas={overview.areas} state={run} onError={onError} />
      ) : overview.edits && page === IMPORT ? (
        <ImportPage areas={overview.areas} state={run} onError={onError} />
      ) : page === ALBUMS ? (
        <AlbumsPage overview={overview} onError={onError} />
      ) : overview.edits && page === CAMERAS ? (
        <CamerasPage state={run} onError={onError} />
      ) : page === PLACES ? (
        <PlacesPage areas={overview.areas} state={run} onError={onError} />
      ) : page === METERS && (overview.meters || !overview.metersOffered) ? (
        <MetersPage state={run} onChanged={onRefresh} onError={onError} />
      ) : page === YEARBOOK ? (
        <YearbookPage overview={overview} onError={onError} />
      ) : page === PEOPLE ? (
        <PeoplePage state={run} onError={onError} />
      ) : overview.edits && person ? (
        <FacesPage key={person} name={person} state={run} onError={onError} />
      ) : theme ? (
        <CollagePage key={theme} theme={theme} onError={onError} />
      ) : overview.deletes && review ? (
        <ReviewPage
          key={review}
          kind={review}
          state={run}
          onChanged={onRefresh}
          onError={onError}
        />
      ) : isMap(page) ? (
        <MapPage state={run} onError={onError} />
      ) : stack !== null ? (
        <StackPage
          key={stack}
          photo={stack}
          state={run}
          onChanged={onRefresh}
          onError={onError}
        />
      ) : criteriaOf(page) ? (
        <Search
          key={`${criteriaOf(page)?.album}/${criteriaOf(page)?.person}`}
          overview={overview}
          onOutdated={onRefresh}
          onError={onError}
        />
      ) : (
        <Photos
          overview={overview}
          position={position}
          memories={memories}
          onOutdated={onRefresh}
          onError={onError}
        />
      )}
      </CollectingProvider>
      </Notices>
      </MayDelete.Provider>
      </MayChange.Provider>
      </AreasContext.Provider>
    </EditsContext.Provider>
  );
}

interface PhotosProps {
  overview: Overview;
  position: RefObject<number | null>;
  memories: ReturnType<typeof useMemories>;
  onOutdated: () => Promise<void>;
  onError: (error: unknown) => void;
}

function Photos({ overview, position, memories, onOutdated, onError }: PhotosProps) {
  const { months, run } = overview;
  const library = useLibrary(run?.id, api, onOutdated, onError);

  return (
    <main class="photos">
      <PageHeader title={t("Photos")}>
        <AccountLink user={overview.user} />
      </PageHeader>
      {overview.stored && (
        <p role="status" class="warning">
          {t("No connection. You see the state of {date}. Changes need a connection.", { date: dateTime(overview.stored) })}
        </p>
      )}
      {run?.state === "failed" && <p class="warning">{runSummary(run)}</p>}
      {overview.admin &&
        warnings(overview).map((text) => (
          <p key={text} class="warning">
            {text} <a href={ADMIN}>{t("Administration")}</a>
          </p>
        ))}
      {months.length === 0 && (
        <p class="dim">{run ? t("No photos yet.") : runSummary(run)}</p>
      )}
      {memories && memories.list.length + memories.cards.length > 0 && <Memories {...memories} />}
      {months.length > 0 && library && (
        <Timeline months={months} library={library} position={position} onProblem={onOutdated} />
      )}
    </main>
  );
}

function Account({ overview, onRefresh, onError }: Pick<HomeProps, "overview" | "onRefresh" | "onError">) {
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  return (
    <main>
      <PageHeader title={t("Account")} back={["#", t("Photos")]} />
      <p class={overview.run?.state === "failed" ? "warning" : "dim"}>{runSummary(overview.run)}</p>
      {overview.backup && (
        <p class={overview.backup.late ? "warning" : "dim"}>{backupSummary(overview.backup)}</p>
      )}
      {overview.logCopy && (
        <p class={overview.logCopy.failed ? "warning" : "dim"}>{copySummary(overview.logCopy)}</p>
      )}
      <section>
        <h2>{t("Areas")}</h2>
        <ul>
          {overview.areas.map((area) => (
            <li key={area.id}>
              <b>{area.name}</b>
              <span class="dim">{mediaSummary(area)}</span>
            </li>
          ))}
        </ul>
      </section>
      {overview.admin && (
        <section>
          <h2>{t("Administration")}</h2>
          <p>
            <a class="button" href={ADMIN}>
              {t("Users, storage locations and log")}
            </a>
          </p>
        </section>
      )}
      <Devices user={overview.user} onError={onError} />
      <section>
        <LanguageChoice />
        <ExpertChoice />
      </section>
      {overview.metersOffered && (
        <section>
          <h2>{t("Meters")}</h2>
          <label class="check">
            <input
              type="checkbox"
              checked={overview.meters}
              onChange={(event) =>
                void api.changeAccount({ meters: event.currentTarget.checked }).then(onRefresh, onError)
              }
            />
            {t("Show me meter readings")}
          </label>
        </section>
      )}
      {overview.sharing && <SharedLinks />}
      {overview.notifications && <NotificationSettings />}
      <OwnPassword onError={onError} />
      <HiddenThemes onError={onError} />
      <ProgramAccess areas={overview.areas} onError={onError} />
      <p class="dim source">
        {t("Place data:")}{" "}
        <a href="https://www.geonames.org/" rel="noreferrer">
          GeoNames
        </a>
        ,{" "}
        <a href="https://creativecommons.org/licenses/by/4.0/" rel="noreferrer">
          CC BY 4.0
        </a>
      </p>
    </main>
  );
}

function Devices({ user, onError }: { user: string; onError: (error: unknown) => void }) {
  const [devices, setDevices] = useState<Device[]>([]);

  const load = useCallback(() => api.devices().then(setDevices, onError), [onError]);
  useEffect(() => void load(), [load]);

  async function signOut(device: Device) {
    try {
      await (device.current ? api.signOut() : api.revoke(device.id));
    } catch (error) {
      // 404: the device was already signed out elsewhere. The list below shows that.
      if (!(error instanceof ApiError && error.status === 404)) return onError(error);
    }
    await load();
  }

  return (
    <section>
      <h2>{t("Signed-in devices of {user}", { user })}</h2>
      <ul>
        {devices.map((device) => (
          <li key={device.id}>
            <span>
              <b>{deviceName(device.device)}</b>
              <small class="dim">
                {device.current ? t("This device") : t("Last active: {date}", { date: dateTime(device.last_seen) })}
              </small>
            </span>
            <button type="button" onClick={() => signOut(device)}>
              {t("Sign out")}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
