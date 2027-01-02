import { createPortal } from "preact/compat";
import { useCallback, useEffect, useState } from "preact/hooks";
import { type Album, ApiError, type SharedLink, api } from "./api";
import { randomId } from "./edits";
import { count, day, errorText } from "./format";
import { t } from "./i18n";
import { useNotify } from "./notify";
import { Dialog } from "./selection";

const DAYS = [7, 30, 90, 365];
const SHORTEST_PASSWORD = 6;

/** Creates links to an album for people without an account, and ends them. */
export function ShareLinkButton({ album }: { album: Album }) {
  const [open, setOpen] = useState(false);
  return (
    <p class="choices">
      <button type="button" onClick={() => setOpen(true)}>
        {t("Share by link")}
      </button>
      {open && <ShareLinkDialog album={album} onClose={() => setOpen(false)} />}
    </p>
  );
}

function useLinks() {
  const [links, setLinks] = useState<SharedLink[]>([]);
  // The rest of the page also works without them.
  const load = useCallback(() => api.sharedLinks().then(setLinks, () => undefined), []);
  useEffect(() => void load(), [load]);
  return { links, load };
}

function ShareLinkDialog({ album, onClose }: { album: Album; onClose: () => void }) {
  const { links, load } = useLinks();
  const [days, setDays] = useState(30);
  const [password, setPassword] = useState("");
  const [details, setDetails] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const existing = links.filter((link) => link.album === album.id);

  async function create(event: SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await api.addSharedLink({ id: randomId(), album: album.id, days, password: password || null, details });
      setPassword("");
      await load();
    } catch (error) {
      setProblem(reason(error));
    }
    setBusy(false);
  }

  return createPortal(
    <Dialog title={t("Share “{name}” by link", { name: album.name })} onClose={onClose}>
      <p class="dim">
        {t("Everybody with the link sees the photos of this album, without an account. Photos added later appear as well. Videos and places are not shown.")}
      </p>
      <Links links={existing} onChanged={load} />
      <form onSubmit={create}>
        <label>
          {t("Valid for")}
          <select value={days} onChange={(event) => setDays(Number(event.currentTarget.value))}>
            {DAYS.map((days) => (
              <option key={days} value={days}>
                {count(days, t("day"), t("days"))}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("Password, if you want one")}
          <input
            type="text"
            autocomplete="off"
            autocapitalize="off"
            minLength={SHORTEST_PASSWORD}
            maxLength={200}
            value={password}
            onInput={(event) => setPassword(event.currentTarget.value)}
          />
        </label>
        <label class="check">
          <input type="checkbox" checked={details} onChange={(event) => setDetails(event.currentTarget.checked)} />
          {t("Also show dates and descriptions")}
        </label>
        <p role="status" class="warning">{problem}</p>
        <button type="submit" class="primary" disabled={busy}>
          {busy ? t("The photos are being prepared …") : t("Create link")}
        </button>
      </form>
    </Dialog>,
    document.body,
  );
}

function reason(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) return t("This album contains no photos that could be shown.");
  if (error instanceof ApiError && error.status === 507) return t("There is not enough space on the device of Picstead.");
  return errorText(error);
}

/** All links to albums that this account may change, on the page “Account” */
export function SharedLinks() {
  const { links, load } = useLinks();
  return (
    <section>
      <h2>{t("Shared albums")}</h2>
      <p class="dim">
        {links.length
          ? t("Everybody with one of these links sees the album.")
          : t("No album is shared by link. You can do this on the page of an album.")}
      </p>
      <Links links={links} onChanged={load} named />
    </section>
  );
}

interface LinksProps {
  links: SharedLink[];
  onChanged: () => Promise<void>;
  named?: boolean;
}

function Links({ links, onChanged, named }: LinksProps) {
  const notify = useNotify();

  async function end({ id }: SharedLink) {
    try {
      await api.endSharedLink(id);
      notify({ text: t("The link no longer works.") });
    } catch (error) {
      // 404: somebody else was faster.
      if (!(error instanceof ApiError && error.status === 404)) notify({ text: errorText(error) });
    }
    await onChanged();
  }

  return (
    <ul class="links">
      {links.map((link) => (
        <li key={link.id}>
          <span>
            {named && <b>{link.name}</b>}
            <small class="dim">
              {t("Until {date}, created by {user}", { date: day(link.until), user: link.user })}
              {link.password && t(", with password")}
            </small>
          </span>
          <p class="choices">
            <SendButton address={link.address} name={link.name} />
            <button type="button" onClick={() => void end(link)}>
              {t("Withdraw")}
            </button>
          </p>
        </li>
      ))}
    </ul>
  );
}

/** Opens the sheet of the system on phones, otherwise copies the address. */
function SendButton({ address, name }: { address: string; name: string }) {
  const notify = useNotify();
  const sheet = "share" in navigator && matchMedia("(pointer: coarse)").matches;

  async function send() {
    try {
      if (sheet) await navigator.share({ title: name, url: address });
      else {
        await navigator.clipboard.writeText(address);
        notify({ text: t("Link copied.") });
      }
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      // Without permission, it can still be copied by hand.
      notify({ text: address });
    }
  }
  return (
    <button type="button" onClick={() => void send()}>
      {sheet ? t("Send link") : t("Copy link")}
    </button>
  );
}
