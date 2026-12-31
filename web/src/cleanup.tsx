import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import { type Cleanup, type Copy, api } from "./api";
import { count, number, takenAt } from "./format";
import { type Edits } from "./edits";
import { useEdits } from "./edits-hook";
import { PACK_SIZE, unpack } from "./library";
import { REVIEWS, reviewAddress } from "./review-page";

interface Props {
  /** Changes with every new index and every change of the trash */
  state: string | undefined;
  onChanged: () => Promise<void>;
  onError: (error: unknown) => void;
}

/** Exact duplicates and the trash. */
export function CleanupPage({ state, onChanged, onError }: Props) {
  const edits = useEdits();
  const [data, setData] = useState<Cleanup | null>(null);
  /** The chosen copy by group, if it is not the suggested one */
  const [kept, setKept] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; undo?: () => void } | null>(null);
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.cleanup().then((loaded) => current && setData(loaded), onError);
    return () => {
      current = false;
    };
  }, [state, onError]);

  const tiles = useTiles(data);

  async function mark(photos: string[], value: 0 | 1) {
    setBusy(true);
    setNotice(null);
    const saved = await saveAll(edits, photos, value);
    if (saved.length < photos.length) {
      setNotice({ text: "Nicht alles wurde gespeichert. Bitte versuche es noch einmal." });
    } else if (value) {
      setNotice({
        text: `${count(saved.length, "Kopie", "Kopien")} im Papierkorb.`,
        undo: () => void mark(saved, 0),
      });
    }
    await onChanged();
    setBusy(false);
  }

  const groups = data?.duplicates.groups ?? [];
  const keepOf = (group: Copy[]) =>
    group.find(({ id }) => id === kept[keyOf(group)])?.id ?? group[0]?.id;
  const othersOf = (group: Copy[]) =>
    group.map(({ id }) => id).filter((id) => id !== keepOf(group));

  return (
    <main class="cleanup" aria-busy={busy || !data}>
      <header>
        <h1>Aufräumen</h1>
        <a class="button" href="#">
          Fotos
        </a>
      </header>
      <p class="dim">
        Der Papierkorb blendet Bilder nur aus. Die Dateien bleiben auf dem Datenspeicher, wo sie
        sind.
      </p>
      {notice && (
        <p role="status" class="message">
          {notice.text}
          {notice.undo && (
            <button type="button" disabled={busy} onClick={notice.undo}>
              Rückgängig
            </button>
          )}
        </p>
      )}

      <h2>Exakte Duplikate</h2>
      {data && <p class="dim">{summary(data)}</p>}
      {groups.length > 1 && (
        <button
          type="button"
          class="primary"
          disabled={busy}
          onClick={() => mark(groups.flatMap(othersOf), 1)}
        >
          Alle Vorschläge übernehmen
        </button>
      )}
      {groups.map((group) => {
        const [first] = group;
        if (!first) return null;
        const others = othersOf(group);
        return (
          <fieldset key={keyOf(group)}>
            <legend>{takenAt(first.takenAt)}</legend>
            <Tile url={tiles.get(first.id)} rotation={edits.get(keepOf(group) ?? "").rotation} />
            <div>
              {group.map((copy) => (
                <label key={copy.id}>
                  <input
                    type="radio"
                    name={keyOf(group)}
                    checked={copy.id === keepOf(group)}
                    onChange={() => setKept((old) => ({ ...old, [keyOf(group)]: copy.id }))}
                  />
                  <CopyName copy={copy} />
                </label>
              ))}
              <button type="button" disabled={busy} onClick={() => mark(others, 1)}>
                {others.length === 1 ? "Andere" : `${others.length} andere`} in den Papierkorb
              </button>
            </div>
          </fieldset>
        );
      })}

      <h2>Aussortieren</h2>
      <p class="dim">
        Vorschläge, die du einzeln durchsiehst. Von selbst passiert nichts.
      </p>
      <p class="choices">
        {REVIEWS.map(([kind, title]) => (
          <a key={kind} class="button" href={reviewAddress(kind)}>
            {title}
            {data && ` (${number.format(data.review[kind])})`}
          </a>
        ))}
      </p>

      <h2>Papierkorb</h2>
      {data && data.trash.total === 0 && <p class="dim">Der Papierkorb ist leer.</p>}
      {data && data.trash.total > data.trash.photos.length && (
        <p class="dim">
          {count(data.trash.total, "Bild", "Bilder")}, die neuesten {data.trash.photos.length} sind
          zu sehen.
        </p>
      )}
      <ul>
        {data?.trash.photos.map((copy) => (
          <li key={copy.id}>
            <Tile url={tiles.get(copy.id)} rotation={0} />
            <span>
              {takenAt(copy.takenAt)}
              <small class="dim">
                <CopyName copy={copy} />
              </small>
            </span>
            <button type="button" disabled={busy} onClick={() => mark([copy.id], 0)}>
              Zurückholen
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}

function summary({ duplicates: { total, groups } }: Cleanup): string {
  if (!total) return "Keine Duplikate gefunden.";
  const shown = total > groups.length ? ` Die ersten ${groups.length} sind zu sehen.` : "";
  const all = count(total, "Bild ist", "Bilder sind");
  return `${all} mehrfach vorhanden.${shown} Behalten wird die ausgewählte Kopie.`;
}

/** Photo numbers never change, so the smallest one names a group in any order. */
function keyOf(group: Copy[]): string {
  return group.reduce((least, { id }) => (id < least ? id : least), group[0]?.id ?? "");
}

/** Returns those that were saved. The service refuses to hide the last copy of a photo. */
async function saveAll(edits: Edits, photos: string[], value: 0 | 1): Promise<string[]> {
  const results = await Promise.allSettled(
    photos.map((photo) => edits.change(photo, "trash", value)),
  );
  return photos.filter((_, index) => results[index]?.status === "fulfilled");
}

function CopyName({ copy }: { copy: Copy }) {
  return (
    <span class="path">
      {copy.name}
      <small class="dim">{copy.folder || "Oberster Ordner"}</small>
    </span>
  );
}

function Tile({ url, rotation }: { url: string | undefined; rotation: number }) {
  return (
    <span class="tile">
      {url && <img src={url} alt="" style={{ transform: `rotate(${rotation}deg)` }} />}
    </span>
  );
}

/** Tiles of the first copy of each group and of the trash, by photo number. */
function useTiles(data: Cleanup | null): Map<string, string> {
  const [tiles, setTiles] = useState(new Map<string, string>());
  useEffect(() => {
    if (!data) return;
    const controller = new AbortController();
    const urls = new Map<string, string>();
    const ids = [
      ...data.duplicates.groups.flatMap(([first]) => (first ? [first.id] : [])),
      ...data.trash.photos.map(({ id }) => id),
    ];
    async function load(run: string) {
      for (let start = 0; start < ids.length; start += PACK_SIZE) {
        const part = ids.slice(start, start + PACK_SIZE);
        const pack = unpack(await api.tiles(run, part, controller.signal));
        if (controller.signal.aborted) return;
        pack.forEach((tile, index) => {
          const id = part[index];
          if (tile && id) urls.set(id, URL.createObjectURL(tile));
        });
        setTiles(new Map(urls));
      }
    }
    // Without tiles the page still works. A new state loads them again.
    load(data.run).catch(() => {});
    return () => {
      controller.abort();
      for (const url of urls.values()) URL.revokeObjectURL(url);
    };
  }, [data]);
  return tiles;
}
