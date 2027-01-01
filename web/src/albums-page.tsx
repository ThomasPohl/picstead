import { useEffect, useLayoutEffect, useMemo, useState } from "preact/hooks";
import { type Album, ApiError, type Overview, api } from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText, takenAt } from "./format";
import { EMPTY, searchAddress } from "./search";
import { Trips } from "./trips";
import { useTiles } from "./tiles-hook";

export const ALBUMS = "#alben";
/** With fewer albums there is no need to search for one. */
const MANY = 12;
/** Where the page was when an album was opened, for the way back */
let position = 0;

interface Props {
  overview: Overview;
  onError: (error: unknown) => void;
}

/** Folders with a name, the latest first. Opening one shows it as a search. */
export function AlbumsPage({ overview, onError }: Props) {
  const edits = useEdits();
  const [found, setFound] = useState<{ run: string; albums: Album[] } | null>(null);
  const [problem, setProblem] = useState("");
  const [name, setName] = useState("");
  const run = overview.run?.id;
  const { collectionVersion } = edits;

  useEffect(() => {
    if (run === undefined) return;
    let current = true;
    api.albums().then(
      (loaded) => current && setFound(loaded),
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      },
    );
    return () => {
      current = false;
    };
  }, [run, collectionVersion, onError]);

  const loaded = found !== null;
  useLayoutEffect(() => {
    window.scrollTo(0, loaded ? position : 0);
    if (loaded) position = 0;
  }, [loaded]);

  const albums = found?.albums ?? [];
  const shown = useMemo(() => matching(albums, name), [albums, name]);
  const tiles = useTiles(found?.run, shown.flatMap(({ cover }) => cover ?? []));
  const areas = new Map(overview.areas.map((area) => [area.id, area.name]));

  return (
    <main class="photos albums" aria-busy={run !== undefined && !loaded && !problem}>
      <header>
        <h1>Alben</h1>
        <a class="button" href="#">
          Fotos
        </a>
      </header>
      {albums.length > MANY && (
        <form role="search" onSubmit={(event) => event.preventDefault()}>
          <input
            type="search"
            aria-label="Album suchen"
            placeholder="Album suchen"
            autocomplete="off"
            value={name}
            onInput={(event) => setName(event.currentTarget.value)}
          />
        </form>
      )}
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (loaded && !shown.length && (albums.length ? "Kein Album gefunden." : NONE))}
      </p>
      {loaded && !name && <Trips state={run} areas={areas} onError={onError} />}
      {groups(shown).map(([title, list]) => (
        <section key={title}>
          <h2>{title}</h2>
          <ul>
            {list.map((album) => {
              const url = tiles.get(album.cover ?? "");
              const { rotation } = edits.get(album.cover ?? "");
              return (
                <li key={album.id}>
                  <a
                    href={searchAddress({ ...EMPTY, album: album.id })}
                    onClick={() => {
                      position = window.scrollY;
                    }}
                  >
                    <span>
                      {url && (
                        <img src={url} alt="" style={{ transform: `rotate(${rotation}deg)` }} />
                      )}
                    </span>
                    {album.name}
                    <small class="dim">{details(album, areas)}</small>
                  </a>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </main>
  );
}

const NONE = "Noch keine Alben. Sie entstehen aus Ordnern mit einem Namen oder über „Auswählen“ bei den Fotos.";

function details({ date, photos, area }: Album, areas: Map<string, string>): string {
  const parts = [
    date && date.length > 4 && takenAt(date),
    count(photos, "Aufnahme", "Aufnahmen"),
    areas.size > 1 && areas.get(area),
  ];
  return parts.filter(Boolean).join(" · ");
}

/** Every word must be somewhere in the name or the date. */
export function matching(albums: Album[], text: string): Album[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return albums.filter(({ name, date }) => {
    const all = `${name} ${date ?? ""}`.toLowerCase();
    return words.every((word) => all.includes(word));
  });
}

/** Those made by hand first, the others by year. Keeps the order within a group. */
export function groups(albums: Album[]): [title: string, albums: Album[]][] {
  const years = new Map<string, Album[]>();
  const own = albums.filter((album) => album.own);
  if (own.length) years.set("Eigene Alben", own);
  for (const album of albums) {
    if (album.own) continue;
    const year = album.date?.slice(0, 4) ?? "Ohne Datum";
    years.set(year, [...(years.get(year) ?? []), album]);
  }
  return [...years];
}
