import { ManualLink } from "./manual";
import { useCallback, useEffect, useState } from "preact/hooks";
import { type Access, type AccessList, type Overview, ApiError, api } from "./api";
import { count, dateTime } from "./format";
import { t } from "./i18n";

const TOOLS: Record<string, string> = {
  overview: t("Overview"),
  search_photos: t("Searched photos"),
  get_photo: t("Details of a photo"),
  list_albums: t("Listed albums"),
};

interface Props {
  areas: Overview["areas"];
  onError: (error: unknown) => void;
}

/** Access for AI programs such as Claude. Hidden unless the configuration allows it. */
export function ProgramAccess({ areas, onError }: Props) {
  const [list, setList] = useState<AccessList | null>(null);
  const [chosen, setChosen] = useState<string[] | null>(null);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => api.access().then(setList, onError), [onError]);
  useEffect(() => void load(), [load]);
  if (!list?.address) return null;
  const selected = chosen ?? list.shared;

  async function add(event: SubmitEvent) {
    event.preventDefault();
    const form = event.currentTarget as HTMLFormElement;
    const name = String(new FormData(form).get("name")).trim();
    setBusy(true);
    try {
      setToken(await api.addAccess(name, selected));
      form.reset();
      setChosen(null);
    } catch (error) {
      onError(error);
    }
    setBusy(false);
    await load();
  }

  async function end(access: Access) {
    try {
      await api.endAccess(access.id);
    } catch (error) {
      // 404: already ended elsewhere. The list below shows that.
      if (!(error instanceof ApiError && error.status === 404)) onError(error);
    }
    await load();
  }

  const names = new Map(areas.map(({ id, name }) => [id, name]));
  return (
    <section>
      <h2>{t("AI access")}</h2>
      <p class="dim">
        {t("With this, AI programs such as Claude can search for photos in the home network and read details such as date, place and album. These details go to the provider of the program, photos do not.")}
      </p>
      <ul>
        {list.access.map((access) => (
          <li key={access.id}>
            <span>
              <b>{access.name}</b>
              <small class="dim">
                {access.areas.map((id) => names.get(id) ?? id).join(", ")}.{" "}
                {access.lastUsed ? t("Last used: {date}", { date: dateTime(access.lastUsed) }) : t("Not used yet")}
              </small>
              {access.uses.length > 0 && (
                <details>
                  <summary>{t("Latest queries")}</summary>
                  {access.uses.map((use, index) => (
                    <small key={index} class="dim">
                      {dateTime(use.at)}: {TOOLS[use.tool] ?? use.tool}
                      {asked(use.arguments)}
                      {use.photos > 0 && t(", {photos} read", { photos: count(use.photos, t("result"), t("results")) })}
                    </small>
                  ))}
                </details>
              )}
            </span>
            <button type="button" onClick={() => void end(access)}>
              {t("Revoke")}
            </button>
          </li>
        ))}
      </ul>
      {token ? (
        <NewToken address={list.address} token={token} onClose={() => setToken("")} />
      ) : (
        <form onSubmit={add}>
          <label>
            {t("Name of the program")}
            <input name="name" placeholder={t("e.g. Claude on the PC")} maxLength={100} autocomplete="off" required />
          </label>
          {areas.map(({ id, name }) => (
            <label key={id} class="check">
              <input
                type="checkbox"
                checked={selected.includes(id)}
                onChange={(event) =>
                  setChosen(
                    event.currentTarget.checked
                      ? [...selected, id]
                      : selected.filter((other) => other !== id),
                  )
                }
              />
              {name}
            </label>
          ))}
          <button type="submit" class="primary" disabled={busy || !selected.length}>
            {t("Create access")}
          </button>
        </form>
      )}
    </section>
  );
}

/** `{"query": "Zoo"}` becomes ` “Zoo”`. Long ones were cut and stay as they are. */
function asked(text: string): string {
  try {
    const values = Object.values(JSON.parse(text) as Record<string, unknown>);
    return values.length ? ` ${t("“{text}”", { text: values.join(", ") })}` : "";
  } catch {
    return ` ${text}`;
  }
}

function NewToken({ address, token, onClose }: { address: string; token: string; onClose: () => void }) {
  const command = `claude mcp add --transport http picstead ${address} --header "Authorization: Bearer ${token}"`;
  return (
    <div role="status">
      <p>
        <b>{t("The key appears only now.")}</b> {t("It is as good as a password.")}
      </p>
      <Copied label={t("Key")} text={token} />
      <Copied label={t("Command for Claude Code")} text={command} />
      <p class="dim"><ManualLink section="ai" text={t("Setup for Claude Desktop, in the manual")} /></p>
      <button type="button" onClick={onClose}>
        {t("Done")}
      </button>
    </div>
  );
}

function Copied({ label, text }: { label: string; text: string }) {
  const [done, setDone] = useState(false);
  return (
    <label>
      {label}
      <input
        readOnly
        value={text}
        onClick={(event) => {
          event.currentTarget.select();
          // Without permission, the text stays selected and can be copied by hand.
          navigator.clipboard?.writeText(text).then(() => setDone(true), () => {});
        }}
      />
      <small class="dim">{done ? t("Copied") : t("Tap to copy")}</small>
    </label>
  );
}
