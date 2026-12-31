import { useCallback, useEffect, useState } from "preact/hooks";
import { ApiError, api, type Device, type Overview } from "./api";
import { dateTime, deviceName, errorText, runSummary, yearSummary } from "./format";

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
            Erneut versuchen
          </button>
        </main>
      );
    case "ready":
      return <Home overview={state.overview} onError={fail} />;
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
      <img src="/icon.svg" alt="" width="72" height="72" />
      <h1>Picstead</h1>
      <form onSubmit={submit}>
        <label>
          Name
          <input name="name" autocomplete="username" autocapitalize="none" required />
        </label>
        <label>
          Passwort
          <input name="password" type="password" autocomplete="current-password" required />
        </label>
        <p role="alert" class="warning">
          {error}
        </p>
        <button type="submit" class="primary" disabled={busy}>
          Anmelden
        </button>
      </form>
    </main>
  );
}

function Home({ overview, onError }: { overview: Overview; onError: (error: unknown) => void }) {
  return (
    <main>
      <h1>Fotos</h1>
      <p class={overview.run?.state === "failed" ? "warning" : "dim"}>{runSummary(overview.run)}</p>
      {overview.areas.map((area) => (
        <section key={area.id}>
          <h2>{area.name}</h2>
          {area.years.length === 0 && <p class="dim">Noch keine Bilder.</p>}
          <ul>
            {area.years.map((year) => (
              <li key={year.year}>
                <b>{year.year}</b>
                <span class="dim">{yearSummary(year)}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <Devices user={overview.user} onError={onError} />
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
      <h2>Angemeldete Geräte von {user}</h2>
      <ul>
        {devices.map((device) => (
          <li key={device.id}>
            <span>
              <b>{deviceName(device.device)}</b>
              <small class="dim">
                {device.current ? "Dieses Gerät" : `Zuletzt aktiv: ${dateTime(device.last_seen)}`}
              </small>
            </span>
            <button type="button" onClick={() => signOut(device)}>
              Abmelden
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
