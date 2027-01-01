import { useCallback, useEffect, useState } from "preact/hooks";
import { type Access, type AccessList, type Overview, ApiError, api } from "./api";
import { count, dateTime } from "./format";

const TOOLS: Record<string, string> = {
  overview: "Überblick",
  search_photos: "Bilder gesucht",
  get_photo: "Angaben zu einem Bild",
  list_albums: "Alben aufgelistet",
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
      <h2>KI-Zugang</h2>
      <p class="dim">
        KI-Programme wie Claude können damit im Heimnetz Bilder suchen und Angaben wie Datum, Ort und
        Album lesen. Diese Angaben gehen an den Anbieter des Programms, Bilder nicht.
      </p>
      <ul>
        {list.access.map((access) => (
          <li key={access.id}>
            <span>
              <b>{access.name}</b>
              <small class="dim">
                {access.areas.map((id) => names.get(id) ?? id).join(", ")}.{" "}
                {access.lastUsed ? `Zuletzt benutzt: ${dateTime(access.lastUsed)}` : "Noch nicht benutzt"}
              </small>
              {access.uses.length > 0 && (
                <details>
                  <summary>Letzte Abfragen</summary>
                  {access.uses.map((use, index) => (
                    <small key={index} class="dim">
                      {dateTime(use.at)}: {TOOLS[use.tool] ?? use.tool}
                      {asked(use.arguments)}
                      {use.photos > 0 && `, ${count(use.photos, "Treffer", "Treffer")} gelesen`}
                    </small>
                  ))}
                </details>
              )}
            </span>
            <button type="button" onClick={() => void end(access)}>
              Widerrufen
            </button>
          </li>
        ))}
      </ul>
      {token ? (
        <NewToken address={list.address} token={token} onClose={() => setToken("")} />
      ) : (
        <form onSubmit={add}>
          <label>
            Name des Programms
            <input name="name" placeholder="z. B. Claude am PC" maxLength={100} autocomplete="off" required />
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
            Zugang anlegen
          </button>
        </form>
      )}
    </section>
  );
}

/** `{"query": "Zoo"}` becomes ` „Zoo“`. Long ones were cut and stay as they are. */
function asked(text: string): string {
  try {
    const values = Object.values(JSON.parse(text) as Record<string, unknown>);
    return values.length ? ` „${values.join(", ")}“` : "";
  } catch {
    return ` ${text}`;
  }
}

function NewToken({ address, token, onClose }: { address: string; token: string; onClose: () => void }) {
  const command = `claude mcp add --transport http picstead ${address} --header "Authorization: Bearer ${token}"`;
  return (
    <div role="status">
      <p>
        <b>Der Schlüssel erscheint nur jetzt.</b> Er gilt wie ein Passwort.
      </p>
      <Copied label="Schlüssel" text={token} />
      <Copied label="Befehl für Claude Code" text={command} />
      <p class="dim">Die Einrichtung für Claude Desktop steht in der Anleitung zu Picstead.</p>
      <button type="button" onClick={onClose}>
        Fertig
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
      <small class="dim">{done ? "Kopiert" : "Zum Kopieren antippen"}</small>
    </label>
  );
}
