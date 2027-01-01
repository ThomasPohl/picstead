import { type ComponentChildren } from "preact";
import { useCallback, useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Admin, type AreaSettings, type Folders, type RestoreTest, type RunState, ApiError, api } from "./api";
import { CHANGES, problemText, progressText, restoreText, runText } from "./admin";
import { dateTime } from "./format";
import { PageHeader } from "./page-header";

export const ADMIN = "#verwaltung";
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
      <PageHeader title="Verwaltung" back={["#konto", "Konto"]} />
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
      <h2>Backup der Fotos</h2>
      {test ? (
        restoreText(test).map((text, index) => (
          <p key={text} class={!test.passed ? "warning" : index ? "dim" : undefined}>
            {text}
          </p>
        ))
      ) : (
        <p class="dim">
          Noch keine Probe-Rücksicherung geprüft. Hole dafür einen Ordner aus dem Backup zurück und
          starte auf dem Gerät: picstead check-backup ORDNER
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
        Zum Ändern dein Passwort eingeben
        <input name="password" type="password" autocomplete="current-password" required />
      </label>
      {message}
      <p class="actions">
        <button type="submit" disabled={busy}>
          Entsperren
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
        <h2>Indexierung</h2>
        {state && (
          <>
            <p class={!running && last?.state === "failed" ? "warning" : undefined}>
              {running
                ? progressText(running)
                : state.request === "waiting"
                  ? "Angefordert. Der Lauf beginnt gleich."
                  : last
                    ? runText(last)
                    : "Noch kein Lauf beendet."}
            </p>
            {running && running.total ? (
              <progress max={running.total} value={running.done ?? 0} aria-label="Fortschritt" />
            ) : null}
            {state.request === "stuck" && (
              <p class="warning">
                Der angeforderte Lauf hat nicht begonnen. Auf dem Gerät fehlt vielleicht
                picstead-run.path, siehe Anleitung.
              </p>
            )}
            {canStart && !running && state.request !== "waiting" && (
              <p>
                <button type="button" disabled={busy} onClick={() => void start(api.startRun)}>
                  Jetzt einlesen
                </button>
              </p>
            )}
            {message}
            {state.runs.length > 1 && (
              <details>
                <summary>Frühere Läufe</summary>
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
      <h2>Protokoll</h2>
      <label class="check">
        <input
          type="checkbox"
          checked={all}
          onChange={(event) => setAll(event.currentTarget.checked)}
        />
        Auch gewöhnliche Meldungen zeigen
      </label>
      {shown.length === 0 && <p class="dim">Keine Probleme.</p>}
      <div class="log" tabIndex={0} role="region" aria-label="Meldungen des Laufs">
        {shown.map((message, index) => (
          <small key={index} class={message.level === "info" ? "dim entry" : "entry"}>
            {dateTime(message.at)}:{" "}
            {message.text ?? "Eine Datei in einem Bereich, zu dem du nicht gehörst"}
          </small>
        ))}
      </div>
      <h3>Änderungen der Verwaltung</h3>
      {state.changes.length === 0 && <p class="dim">Noch keine.</p>}
      <div class="log" tabIndex={0} role="region" aria-label="Änderungen der Verwaltung">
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
      <h2>Benutzer</h2>
      <ul>
        {admin.users.map((one) => (
          <li key={one.name} class={edited === one.name && open ? "edited" : undefined}>
            <span>
              <b>{one.name}</b>
              <small class="dim">
                {one.admin && "Darf verwalten. "}
                {one.lastSeen ? `Zuletzt aktiv: ${dateTime(one.lastSeen)}` : "Nicht angemeldet"}
              </small>
            </span>
            {open && one.name !== user && (
              <button
                type="button"
                aria-expanded={edited === one.name}
                onClick={() => setEdited(edited === one.name ? null : one.name)}
              >
                {edited === one.name ? "Schließen" : "Ändern"}
              </button>
            )}
            {open && edited === one.name && (
              <UserForm name={one.name} admin={one.admin} onDone={done} onError={onError} />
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
              Benutzer anlegen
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
      <small class="dim">Mindestens {SHORTEST_PASSWORD} Zeichen</small>
    </label>
  );
}

interface FormProps {
  onDone: () => Promise<void>;
  onError: OnError;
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
          }),
        );
      }}
    >
      <label>
        Name
        <input name="name" maxLength={50} autocomplete="off" autocapitalize="none" required />
      </label>
      <PasswordField label="Erstes Passwort" required />
      <label class="check">
        <input type="checkbox" name="admin" />
        Darf Picstead verwalten
      </label>
      <p class="dim">
        Welche Bilder die Person sieht, legst du danach bei den Speicherorten fest. Ihr Passwort
        kann sie unter „Konto“ selbst ändern.
      </p>
      {message}
      <p class="actions">
        <button type="button" onClick={onClose}>
          Abbrechen
        </button>
        <button type="submit" disabled={busy}>
          Anlegen
        </button>
      </p>
    </form>
  );
}

function UserForm({ name, admin, onDone, onError }: FormProps & { name: string; admin: boolean }) {
  const { busy, message, start } = useAction(onDone, onError);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const password = String(data.get("password"));
        const wanted = data.has("admin");
        void start(() =>
          api.changeUser(name, {
            ...(password ? { password } : {}),
            ...(wanted !== admin ? { admin: wanted } : {}),
          }),
        );
      }}
    >
      <PasswordField label="Neues Passwort" required={false} />
      <p class="dim">Ein neues Passwort meldet {name} auf allen Geräten ab.</p>
      <label class="check">
        <input type="checkbox" name="admin" defaultChecked={admin} />
        Darf Picstead verwalten
      </label>
      {message}
      <p class="actions">
        <Confirmed
          label="Löschen"
          question={`${name} endgültig löschen? Bilder bleiben erhalten.`}
          busy={busy}
          onConfirm={() => void start(() => api.removeUser(name))}
        />
        <button type="submit" disabled={busy}>
          Speichern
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
        Nein
      </button>
      <button type="button" disabled={props.busy} onClick={props.onConfirm}>
        Ja, {props.label.toLowerCase()}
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
      <h2>Speicherorte</h2>
      <p class="dim">
        Jeder Speicherort ist ein Ordner mit Bildern. Nur die ausgewählten Personen sehen sie, und
        nur sie können den Speicherort ändern.
      </p>
      <ul>
        {admin.areas.map((area) => (
          <li key={area.id} class={edited === area.id && open ? "edited" : undefined}>
            <span>
              <b>{area.name}</b>
              <small class="dim path">{area.path}</small>
              <small class="dim">{area.members.join(", ") || "Niemand"}</small>
            </span>
            {open && admin.editable && area.mine && edited !== area.id && (
              <button type="button" onClick={() => setEdited(area.id)}>
                Ändern
              </button>
            )}
            {open && edited === area.id && form(area)}
          </li>
        ))}
      </ul>
      {!admin.editable && (
        <p class="dim">Die Konfigurationsdatei legt sie fest. Hier lassen sie sich nicht ändern.</p>
      )}
      {open &&
        admin.editable &&
        (edited === "" ? (
          form(null)
        ) : admin.roots.length ? (
          <p class="actions">
            <button type="button" onClick={() => setEdited("")}>
              Speicherort hinzufügen
            </button>
          </p>
        ) : (
          <p class="dim">
            Für neue Speicherorte muss die Konfigurationsdatei mit photo_roots einen Ordner freigeben.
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
        <b>Ordner:</b> {path || "noch nicht gewählt"}{" "}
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
            Anderen Ordner wählen
          </button>
        )
      )}
      <label>
        Name
        <input
          value={name}
          maxLength={50}
          autocomplete="off"
          onInput={(event) => setValue({ ...value, name: event.currentTarget.value })}
          required
        />
      </label>
      <fieldset>
        <legend>Wer sieht die Bilder?</legend>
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
        <p class="warning">Ohne dich selbst kannst du ihn danach nicht mehr ändern.</p>
      )}
      {message}
      <p class="actions">
        {area && (
          <Confirmed
            label="Entfernen"
            question={`${area.name} aus Picstead entfernen? Die Dateien bleiben, wo sie sind.`}
            busy={busy}
            onConfirm={() => void start(() => api.removeArea(area.id))}
          />
        )}
        <button type="button" onClick={onClose}>
          Abbrechen
        </button>
        <button type="submit" disabled={busy || !path || !members.length}>
          Speichern
        </button>
      </p>
      <p class="dim">Neue Bilder erscheinen nach dem nächsten Lauf.</p>
    </form>
  );
}

interface ChooserProps {
  onChoose: (path: string, name: string) => void;
  onError: OnError;
}

function FolderChooser({ onChoose, onError }: ChooserProps) {
  // The way to the open folder. The first entry stands for all places.
  const [way, setWay] = useState([{ path: "", name: "Alle" }]);
  const [found, setFound] = useState<Folders | null>(null);
  const here = way[way.length - 1]!;
  const { message, start } = useAction(() => {}, onError);

  useEffect(() => {
    setFound(null);
    void start(async () => setFound(await api.folders(here.path)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [here.path]);

  return (
    <div class="folders" role="group" aria-label="Ordner wählen">
      <div class="bar">
        {way.length > 1 && (
          <button type="button" onClick={() => setWay(way.slice(0, -1))}>
            Zurück
          </button>
        )}
        <b>{here.path ? here.name : "Ordner wählen"}</b>
        {here.path && (
          <button type="button" class="chosen" onClick={() => onChoose(here.path, here.name)}>
            Diesen nehmen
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
      {found && found.folders.length === 0 && <p class="dim">Keine Ordner darin.</p>}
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
        <summary>Passwort ändern</summary>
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
            Bisheriges Passwort
            <input name="current" type="password" autocomplete="current-password" required />
          </label>
          <PasswordField label="Neues Passwort" required />
          <p class="dim">
            Danach meldest du dich auf allen Geräten neu an. Zugänge für KI-Programme enden.
          </p>
          {message}
          <p class="actions">
            <button type="submit" disabled={busy}>
              Passwort ändern
            </button>
          </p>
        </form>
      </details>
    </section>
  );
}
