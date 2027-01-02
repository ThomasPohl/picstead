import { ManualLink } from "./manual";
import { type ComponentChildren } from "preact";
import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Account, type Admin, type AreaSettings, type Folders, type RestoreTest, type RunState, ApiError, api } from "./api";
import { CHANGES, problemText, progressText, restoreText, runText } from "./admin";
import { dateTime } from "./format";
import { PageHeader } from "./page-header";
import { t } from "./i18n";

export const ADMIN = "#admin";
const POLL = 4000;
const SHORTEST_PASSWORD = 10;

type OnError = (error: unknown) => void;

interface Props {
  user: string;
  onChanged: () => Promise<void>;
  onError: OnError;
}

export function AdminPage({ user, onChanged, onError }: Props) {
  const [admin, setAdmin] = useState<Admin | null>(null);
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  const load = useCallback(() => api.admin().then(setAdmin, onError), [onError]);
  useEffect(() => void load(), [load]);

  const changed = useCallback(async () => {
    await load();
    await onChanged();
  }, [load, onChanged]);

  // The forms vanish when the service would ask for the password again.
  const left = admin?.unlocked ?? 0;
  useEffect(() => {
    if (!left) return;
    const timer = setTimeout(() => void load(), (left + 1) * 1000);
    return () => clearTimeout(timer);
  }, [left, load]);

  const open = left > 0;
  return (
    <main>
      <PageHeader title={t("Administration")} back={["#account", t("Account")]} />
      {admin && (
        <>
          {!open && <Unlock onDone={load} onError={onError} />}
          <Runs canStart={admin.canStart && open} onError={onError}>
            <Restored test={admin.restoreTest} />
            <Users admin={admin} user={user} open={open} onChanged={changed} onError={onError} />
            <AreaList admin={admin} user={user} open={open} onChanged={changed} onError={onError} />
          </Runs>
        </>
      )}
    </main>
  );
}

/** Whether somebody has ever tried to bring photos back */
function Restored({ test }: { test: RestoreTest | null }) {
  return (
    <section>
      <h2>{t("Backup of the photos")}</h2>
      {test ? (
        restoreText(test).map((text, index) => (
          <p key={text} class={!test.passed ? "warning" : index ? "dim" : undefined}>
            {text}
          </p>
        ))
      ) : (
        <p class="dim">
          {t("No trial restore checked yet. Restore a folder from the backup for this and start on the device: picstead check-backup FOLDER")}
        </p>
      )}
    </section>
  );
}

/** Runs something for a form and shows below it why it did not work. */
function useAction(onDone: () => unknown, onError: OnError) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function start(action: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    try {
      await action();
      await onDone();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onError(error);
      else setProblem(problemText(error));
    }
    setBusy(false);
  }
  const message = problem && (
    <p role="alert" class="warning">
      {problem}
    </p>
  );
  return { busy, message, start };
}

function Unlock({ onDone, onError }: { onDone: () => unknown; onError: OnError }) {
  const { busy, message, start } = useAction(onDone, onError);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        void start(() => api.unlock(String(data.get("password"))));
      }}
    >
      <label>
        {t("Enter your password to make changes")}
        <input name="password" type="password" autocomplete="current-password" required />
      </label>
      {message}
      <p class="actions">
        <button type="submit" disabled={busy}>
          {t("Unlock")}
        </button>
      </p>
    </form>
  );
}

interface RunsProps {
  canStart: boolean;
  onError: OnError;
  children: ComponentChildren;
}

/** State of the run above the children, its messages below */
function Runs({ canStart, onError, children }: RunsProps) {
  const [state, setState] = useState<RunState | null>(null);
  const load = useCallback(
    () =>
      api.runState().then(setState, (error) => {
        // The next attempt follows soon.
        if (error instanceof ApiError && [401, 403].includes(error.status)) onError(error);
      }),
    [onError],
  );
  useEffect(() => {
    void load();
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, POLL);
    return () => clearInterval(timer);
  }, [load]);
  const { busy, message, start } = useAction(load, onError);
  const last = state?.runs[0];
  const running = state?.running;

  return (
    <>
      <section>
        <h2>{t("Indexing")}</h2>
        {state && (
          <>
            <p class={!running && last?.state === "failed" ? "warning" : undefined}>
              {running
                ? progressText(running)
                : state.request === "waiting"
                  ? t("Requested. The run is about to start.")
                  : last
                    ? runText(last)
                    : t("No run has finished yet.")}
            </p>
            {running && running.total ? (
              <progress max={running.total} value={running.done ?? 0} aria-label={t("Progress")} />
            ) : null}
            {state.request === "stuck" && (
              <p class="warning">
                {t("The requested run has not started. Maybe picstead-run.path is missing on the device.")}{" "}
                <ManualLink section="updating" text={t("Open the manual")} />
              </p>
            )}
            {canStart && !running && state.request !== "waiting" && (
              <p>
                <button type="button" disabled={busy} onClick={() => void start(api.startRun)}>
                  {t("Index now")}
                </button>
              </p>
            )}
            {message}
            {state.runs.length > 1 && (
              <details>
                <summary>{t("Earlier runs")}</summary>
                {state.runs.slice(1).map((run) => (
                  <small key={run.started_at} class="dim entry">
                    {runText(run)}
                  </small>
                ))}
              </details>
            )}
          </>
        )}
      </section>
      {children}
      {state && <Log state={state} />}
    </>
  );
}

function Log({ state }: { state: RunState }) {
  const [all, setAll] = useState(false);
  const problems = state.messages.filter(({ level }) => level !== "info");
  const shown = all ? state.messages : problems;
  return (
    <section>
      <h2>{t("Log")}</h2>
      <label class="check">
        <input
          type="checkbox"
          checked={all}
          onChange={(event) => setAll(event.currentTarget.checked)}
        />
        {t("Also show ordinary messages")}
      </label>
      {shown.length === 0 && <p class="dim">{t("No problems.")}</p>}
      <div class="log" tabIndex={0} role="region" aria-label={t("Messages of the run")}>
        {shown.map((message, index) => (
          <small key={index} class={message.level === "info" ? "dim entry" : "entry"}>
            {dateTime(message.at)}:{" "}
            {message.text ?? t("A file in an area that you do not belong to")}
          </small>
        ))}
      </div>
      <h3>{t("Changes to the administration")}</h3>
      {state.changes.length === 0 && <p class="dim">{t("None yet.")}</p>}
      <div class="log" tabIndex={0} role="region" aria-label={t("Changes to the administration")}>
        {state.changes.map((change, index) => (
          <small key={index} class="entry">
            {dateTime(change.at)}, {change.user}: {CHANGES[change.action] ?? change.action}
            {change.detail && ` (${change.detail})`}
          </small>
        ))}
      </div>
    </section>
  );
}

interface ListProps {
  admin: Admin;
  user: string;
  open: boolean;
  onChanged: () => Promise<void>;
  onError: OnError;
}

function Users({ admin, user, open, onChanged, onError }: ListProps) {
  const [edited, setEdited] = useState<string | null>(null);
  const done = async () => {
    setEdited(null);
    await onChanged();
  };
  return (
    <section>
      <h2>{t("Users")}</h2>
      <ul>
        {admin.users.map((one) => (
          <li key={one.name} class={edited === one.name && open ? "edited" : undefined}>
            <span>
              <b>{one.name}</b>
              <small class="dim">
                {one.admin && t("May manage. ")}
                {!one.edits ? t("May only view. ") : !one.deletes && t("May not delete. ")}
                {one.lastSeen ? t("Last active: {date}", { date: dateTime(one.lastSeen) }) : t("Not signed in")}
              </small>
            </span>
            {open && one.name !== user && (
              <button
                type="button"
                aria-expanded={edited === one.name}
                onClick={() => setEdited(edited === one.name ? null : one.name)}
              >
                {edited === one.name ? t("Close") : t("Change")}
              </button>
            )}
            {open && edited === one.name && (
              <UserForm account={one} offersMeters={admin.meters} onDone={done} onError={onError} />
            )}
          </li>
        ))}
      </ul>
      {open &&
        (edited === "" ? (
          <NewUser onDone={done} onClose={() => setEdited(null)} onError={onError} />
        ) : (
          <p class="actions">
            <button type="button" onClick={() => setEdited("")}>
              {t("Create user")}
            </button>
          </p>
        ))}
    </section>
  );
}

function PasswordField({ label, required }: { label: string; required: boolean }) {
  return (
    <label>
      {label}
      <input
        name="password"
        type="password"
        autocomplete="new-password"
        minLength={SHORTEST_PASSWORD}
        maxLength={200}
        required={required}
      />
      <small class="dim">{t("At least")} {SHORTEST_PASSWORD} {t("characters")}</small>
    </label>
  );
}

interface FormProps {
  onDone: () => Promise<void>;
  onError: OnError;
}

/** What a person may do with the photos they see. Who changes nothing deletes nothing either. */
function Rights({ edits, deletes }: Pick<Account, "edits" | "deletes">) {
  const [changing, setChanging] = useState(edits);
  const [deleting, setDeleting] = useState(deletes);
  return (
    <>
      <label class="check">
        <input
          type="checkbox"
          name="edits"
          checked={changing}
          onChange={(event) => setChanging(event.currentTarget.checked)}
        />
        {t("May change photos")}
      </label>
      <p class="dim">
        {t("Without this right, the person can only view, search, share and download photos.")}
      </p>
      <label class="check">
        <input
          type="checkbox"
          name="deletes"
          disabled={!changing}
          checked={changing && deleting}
          onChange={(event) => setDeleting(event.currentTarget.checked)}
        />
        {t("May delete photos")}
      </label>
    </>
  );
}

function NewUser({ onDone, onClose, onError }: FormProps & { onClose: () => void }) {
  const { busy, message, start } = useAction(onDone, onError);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        void start(() =>
          api.addUser({
            name: String(data.get("name")),
            password: String(data.get("password")),
            admin: data.has("admin"),
            edits: data.has("edits"),
            // Not asked for without the first one
            deletes: data.has("deletes") || !data.has("edits"),
          }),
        );
      }}
    >
      <label>
        {t("Name")}
        <input name="name" maxLength={50} autocomplete="off" autocapitalize="none" required />
      </label>
      <PasswordField label={t("First password")} required />
      <label class="check">
        <input type="checkbox" name="admin" />
        {t("May manage Picstead")}
      </label>
      <Rights edits deletes />
      <p class="dim">
        {t("Afterwards, you choose at the storage locations which photos this person sees. They can change their password themselves under “Account”.")}
      </p>
      {message}
      <p class="actions">
        <button type="button" onClick={onClose}>
          {t("Cancel")}
        </button>
        <button type="submit" disabled={busy}>
          {t("Create")}
        </button>
      </p>
    </form>
  );
}

function UserForm({
  account: { name, admin, meters, edits, deletes },
  offersMeters,
  onDone,
  onError,
}: FormProps & { account: Account; offersMeters: boolean }) {
  const { busy, message, start } = useAction(onDone, onError);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const password = String(data.get("password"));
        const wanted = data.has("admin");
        const changing = data.has("edits");
        // Stays as it is while the person cannot change anything anyway
        const deleting = changing ? data.has("deletes") : deletes;
        const shown = offersMeters ? data.has("meters") : meters;
        void start(() =>
          api.changeUser(name, {
            ...(password ? { password } : {}),
            ...(wanted !== admin ? { admin: wanted } : {}),
            ...(shown !== meters ? { meters: shown } : {}),
            ...(changing !== edits ? { edits: changing } : {}),
            ...(deleting !== deletes ? { deletes: deleting } : {}),
          }),
        );
      }}
    >
      <PasswordField label={t("New password")} required={false} />
      <p class="dim">{t("A new password signs")} {name} {t("out on all devices.")}</p>
      <label class="check">
        <input type="checkbox" name="admin" defaultChecked={admin} />
        {t("May manage Picstead")}
      </label>
      <Rights edits={edits} deletes={deletes} />
      {offersMeters && (
        <label class="check">
          <input type="checkbox" name="meters" defaultChecked={meters} />
          {t("Sees meter readings")}
        </label>
      )}
      {message}
      <p class="actions">
        <Confirmed
          label={t("Delete")}
          question={t("Delete {name} for good? Photos are kept.", { name })}
          busy={busy}
          onConfirm={() => void start(() => api.removeUser(name))}
        />
        <button type="submit" disabled={busy}>
          {t("Save")}
        </button>
      </p>
    </form>
  );
}

/** A button that asks once before it does something */
function Confirmed(props: {
  label: string;
  question: string;
  busy: boolean;
  onConfirm: () => void;
}) {
  const [asked, setAsked] = useState(false);
  if (!asked) {
    return (
      <button type="button" onClick={() => setAsked(true)}>
        {props.label}
      </button>
    );
  }
  return (
    <span class="question" role="group" aria-label={props.label}>
      <span>{props.question}</span>
      <button type="button" onClick={() => setAsked(false)}>
        {t("No")}
      </button>
      <button type="button" disabled={props.busy} onClick={props.onConfirm}>
        {t("Yes,")} {props.label.toLowerCase()}
      </button>
    </span>
  );
}

function AreaList({ admin, user, open, onChanged, onError }: ListProps) {
  const [edited, setEdited] = useState<string | null>(null);
  const done = async () => {
    setEdited(null);
    await onChanged();
  };
  const form = (area: Admin["areas"][number] | null) => (
    <AreaForm
      key={area?.id ?? ""}
      area={area}
      admin={admin}
      user={user}
      onDone={done}
      onClose={() => setEdited(null)}
      onError={onError}
    />
  );
  return (
    <section>
      <h2>{t("Storage locations")}</h2>
      <p class="dim">
        {t("Each storage location is a folder with photos. Only the chosen people see them, and only they can change the storage location.")}
      </p>
      <ul>
        {admin.areas.map((area) => (
          <li key={area.id} class={edited === area.id && open ? "edited" : undefined}>
            <span>
              <b>{area.name}</b>
              <small class="dim path">{area.path}</small>
              <small class="dim">{area.members.join(", ") || t("Nobody")}</small>
            </span>
            {open && admin.editable && area.mine && edited !== area.id && (
              <button type="button" onClick={() => setEdited(area.id)}>
                {t("Change")}
              </button>
            )}
            {open && edited === area.id && form(area)}
          </li>
        ))}
      </ul>
      {!admin.editable && (
        <p class="dim">{t("The configuration file defines them. They cannot be changed here.")}</p>
      )}
      {open &&
        admin.editable &&
        (edited === "" ? (
          form(null)
        ) : admin.roots.length ? (
          <p class="actions">
            <button type="button" onClick={() => setEdited("")}>
              {t("Add storage location")}
            </button>
          </p>
        ) : (
          <p class="dim">
            {t("For new storage locations, the configuration file has to allow a folder with photo_roots.")}
          </p>
        ))}
    </section>
  );
}

interface AreaFormProps extends FormProps {
  area: Admin["areas"][number] | null;
  admin: Admin;
  user: string;
  onClose: () => void;
}

function AreaForm({ area, admin, user, onDone, onClose, onError }: AreaFormProps) {
  const [value, setValue] = useState<AreaSettings>(
    () => area ?? { name: "", path: "", members: [user] },
  );
  const [choosing, setChoosing] = useState(!area);
  const { busy, message, start } = useAction(onDone, onError);
  const names = [...new Set([...admin.users.map(({ name }) => name), ...value.members])];
  const { name, path, members } = value;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void start(() => api.saveArea(area?.id ?? null, { name, path, members }));
      }}
    >
      <p class="path">
        <b>{t("Folder:")}</b> {path || t("not chosen yet")}{" "}
      </p>
      {choosing ? (
        <FolderChooser
          onError={onError}
          onChoose={(chosen, label) => {
            setChoosing(false);
            setValue({ ...value, path: chosen, name: name || label });
          }}
        />
      ) : (
        admin.roots.length > 0 && (
          <button type="button" onClick={() => setChoosing(true)}>
            {t("Choose another folder")}
          </button>
        )
      )}
      <label>
        {t("Name")}
        <input
          value={name}
          maxLength={50}
          autocomplete="off"
          onInput={(event) => setValue({ ...value, name: event.currentTarget.value })}
          required
        />
      </label>
      <fieldset>
        <legend>{t("Who sees the photos?")}</legend>
        {names.map((one) => (
          <label key={one} class="check">
            <input
              type="checkbox"
              checked={members.includes(one)}
              onChange={(event) =>
                setValue({
                  ...value,
                  members: event.currentTarget.checked
                    ? [...members, one]
                    : members.filter((other) => other !== one),
                })
              }
            />
            {one}
          </label>
        ))}
      </fieldset>
      {!members.includes(user) && (
        <p class="warning">{t("Without yourself, you cannot change it any more afterwards.")}</p>
      )}
      {message}
      <p class="actions">
        {area && (
          <Confirmed
            label={t("Remove")}
            question={t("Remove {name} from Picstead? The files stay where they are.", { name: area.name })}
            busy={busy}
            onConfirm={() => void start(() => api.removeArea(area.id))}
          />
        )}
        <button type="button" onClick={onClose}>
          {t("Cancel")}
        </button>
        <button type="submit" disabled={busy || !path || !members.length}>
          {t("Save")}
        </button>
      </p>
      <p class="dim">{t("New photos appear after the next run.")}</p>
    </form>
  );
}

interface ChooserProps {
  onChoose: (path: string, name: string) => void;
  onError: OnError;
}

function FolderChooser({ onChoose, onError }: ChooserProps) {
  // The way to the open folder. The first entry stands for all places.
  const [way, setWay] = useState([{ path: "", name: t("All") }]);
  const [found, setFound] = useState<Folders | null>(null);
  const here = way[way.length - 1]!;
  const { message, start } = useAction(() => {}, onError);

  useEffect(() => {
    setFound(null);
    void start(async () => setFound(await api.folders(here.path)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [here.path]);

  return (
    <div class="folders" role="group" aria-label={t("Choose folder")}>
      <div class="bar">
        {way.length > 1 && (
          <button type="button" onClick={() => setWay(way.slice(0, -1))}>
            {t("Back")}
          </button>
        )}
        <b>{here.path ? here.name : t("Choose folder")}</b>
        {here.path && (
          <button type="button" class="chosen" onClick={() => onChoose(here.path, here.name)}>
            {t("Take this one")}
          </button>
        )}
      </div>
      {message}
      <ul>
        {found?.folders.map((folder) => (
          <li key={folder.path}>
            <button
              type="button"
              class="plain"
              disabled={!folder.open}
              onClick={() => setWay([...way, folder])}
            >
              {folder.name}
            </button>
          </li>
        ))}
      </ul>
      {found && found.folders.length === 0 && <p class="dim">{t("No folders in here.")}</p>}
    </div>
  );
}

/** For everybody, on the page of the account */
export function OwnPassword({ onError }: { onError: OnError }) {
  // All devices are signed out, so the next request leads to the sign-in.
  const { busy, message, start } = useAction(() => onError(new ApiError(401)), onError);
  return (
    <section>
      <details>
        <summary>{t("Change password")}</summary>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            void start(() =>
              api.changePassword(String(data.get("current")), String(data.get("password"))),
            );
          }}
        >
          <label>
            {t("Current password")}
            <input name="current" type="password" autocomplete="current-password" required />
          </label>
          <PasswordField label={t("New password")} required />
          <p class="dim">
            {t("You then have to sign in again on all devices. Access for AI programs ends.")}
          </p>
          {message}
          <p class="actions">
            <button type="submit" disabled={busy}>
              {t("Change password")}
            </button>
          </p>
        </form>
      </details>
    </section>
  );
}
