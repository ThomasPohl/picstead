import { useCallback, useEffect, useState } from "preact/hooks";
import { type NotificationKind, type Notifications, api } from "./api";
import { errorText } from "./format";
import { language, t } from "./i18n";
import { useNotify } from "./notify";

const KINDS: Record<NotificationKind, string> = {
  run: t("The nightly run has problems"),
  backup: t("The backup of the photos is too old"),
  memories: t("There are photos of this day from earlier years"),
};

/** Notifications for this device. Each one is registered with the maker of its browser. */
export function NotificationSettings() {
  const notify = useNotify();
  const [found, setFound] = useState<Notifications | null>(null);
  const [chosen, setChosen] = useState<NotificationKind[]>([]);
  const [busy, setBusy] = useState(false);
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  const load = useCallback(async () => {
    const answer = await api.notifications();
    setFound(answer);
    setChosen(answer.kinds ?? answer.offered);
    return answer;
  }, []);
  useEffect(() => {
    // The page works without this section as well.
    if (supported) load().then(renew).catch(() => undefined);
  }, [load, supported]);

  if (!supported) {
    return (
      <section>
        <h2>{t("Notifications")}</h2>
        <p class="dim">
          {t("This browser does not support notifications. On an iPhone or iPad, add Picstead to the Home Screen first and open it from there.")}
        </p>
      </section>
    );
  }
  if (!found) return null;

  async function act(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      notify({ text: error instanceof RefusedError ? error.message : errorText(error) });
    }
    setBusy(false);
  }
  const isOn = found.kinds !== null;
  const save = (kinds: NotificationKind[]) => act(async () => {
    await register(found.key, kinds);
    await load();
  });

  return (
    <section>
      <h2>{t("Notifications")}</h2>
      <p class="dim">
        {t("They apply to this device only. They pass through the service of the maker of your browser, encrypted and without names, places or photos.")}
      </p>
      {found.offered.map((kind) => (
        <label key={kind} class="check">
          <input
            type="checkbox"
            checked={chosen.includes(kind)}
            disabled={busy}
            onChange={({ currentTarget: { checked } }) => {
              const next = found.offered.filter((one) => (one === kind ? checked : chosen.includes(one)));
              setChosen(next);
              if (isOn) void save(next);
            }}
          />
          {KINDS[kind]}
        </label>
      ))}
      <p class="choices">
        {isOn ? (
          <>
            <button type="button" disabled={busy} onClick={() => void act(async () => {
              await api.testNotification();
              notify({ text: t("A test is on its way. It can take a few minutes.") });
            })}>
              {t("Send a test")}
            </button>
            <button type="button" disabled={busy} onClick={() => void act(async () => {
              await api.switchNotificationsOff();
              await (await subscription())?.unsubscribe();
              await load();
            })}>
              {t("Switch off on this device")}
            </button>
          </>
        ) : (
          <button type="button" disabled={busy || !chosen.length} onClick={() => void save(chosen)}>
            {t("Switch on on this device")}
          </button>
        )}
      </p>
    </section>
  );
}

/** The language may have changed, and some browsers replace their address now and then. */
async function renew({ key, kinds }: Notifications) {
  if (kinds && Notification.permission === "granted") await register(key, kinds);
}

class RefusedError extends Error {}

async function subscription(): Promise<PushSubscription | null> {
  const registration = await navigator.serviceWorker.getRegistration();
  return (await registration?.pushManager.getSubscription()) ?? null;
}

async function register(key: string, kinds: NotificationKind[]) {
  // Browsers only ask right after a tap, so this has to come first.
  if ((await Notification.requestPermission()) !== "granted") {
    throw new RefusedError(t("Notifications are blocked for this page. You can allow them in the settings of the browser."));
  }
  const registration = await navigator.serviceWorker.getRegistration();
  if (!registration) throw new RefusedError(t("The browser cannot register for notifications at the moment."));
  const options = { userVisibleOnly: true, applicationServerKey: bytesOf(key) };
  let device: PushSubscription;
  try {
    device = await registration.pushManager.subscribe(options).catch(async () => {
      // Picstead was installed anew and has another key now.
      await (await registration.pushManager.getSubscription())?.unsubscribe();
      return registration.pushManager.subscribe(options);
    });
  } catch {
    throw new RefusedError(t("The browser cannot register for notifications at the moment."));
  }
  const { endpoint, keys } = device.toJSON();
  await api.switchNotificationsOn({
    address: endpoint ?? "",
    p256dh: keys?.p256dh ?? "",
    auth: keys?.auth ?? "",
    kinds,
    language,
  });
}

/** The key as browsers want it */
export function bytesOf(key: string): Uint8Array<ArrayBuffer> {
  const text = atob(key.replaceAll("-", "+").replaceAll("_", "/"));
  return Uint8Array.from(text, (character) => character.charCodeAt(0));
}
