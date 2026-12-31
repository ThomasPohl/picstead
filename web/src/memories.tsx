import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { ApiError, api } from "./api";
import { useEdits } from "./edits-hook";
import { yearsAgo } from "./format";
import { unpack } from "./library";
import { EMPTY, searchAddress } from "./search";

export interface Memory {
  year: number;
  photo: string;
  /** Address of the tile */
  url: string;
}

interface Loaded {
  /** Such as "2027-08-03" */
  today: string;
  list: Memory[];
}

/** The date where the device is, not in Greenwich */
function localDate(): string {
  const now = new Date();
  const parts = [now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0"));
  return [now.getFullYear(), ...parts].join("-");
}

/** Lives in the home page, so that the strip is there at once when someone returns. */
export function useMemories(run: string | undefined, onError: (error: unknown) => void) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [today, setToday] = useState(localDate);
  useEffect(() => {
    const update = () => setToday(localDate());
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  useEffect(() => {
    if (run === undefined) return;
    const controller = new AbortController();
    const urls: string[] = [];
    async function load() {
      const { run, years } = await api.memories(today, controller.signal);
      const ids = years.map(({ photo }) => photo);
      const tiles = ids.length ? unpack(await api.tiles(run, ids, controller.signal)) : [];
      if (controller.signal.aborted) return;
      const list = years.flatMap((entry, index) => {
        const tile = tiles[index];
        if (!tile) return [];
        const url = URL.createObjectURL(tile);
        urls.push(url);
        return [{ ...entry, url }];
      });
      setLoaded({ today, list });
    }
    load().catch((error) => {
      // The timeline also works without them.
      if (error instanceof ApiError && error.status === 401) onError(error);
    });
    return () => {
      controller.abort();
      setLoaded(null);
      for (const url of urls) URL.revokeObjectURL(url);
    };
  }, [run, today, onError]);
  return loaded;
}

/** Photos of this day in earlier years. Each one leads to all photos of that day. */
export function Memories({ today, list }: Loaded) {
  const edits = useEdits();
  const strip = useRef<HTMLElement>(null);
  const [, month, day] = today.split("-");

  // Arrives after the timeline. What someone is looking at must not move away.
  const early = useRef(window.scrollY === 0);
  useLayoutEffect(() => {
    if (!early.current) window.scrollBy(0, strip.current?.offsetHeight ?? 0);
  }, []);

  return (
    <section ref={strip} class="memories" aria-label="An diesem Tag">
      <h2>An diesem Tag</h2>
      <ul>
        {list.map(({ year, photo, url }) => (
          <li key={photo}>
            <a href={searchAddress({ ...EMPTY, q: `${day}.${month}.${year}` })}>
              <img
                src={url}
                alt=""
                draggable={false}
                style={{ transform: `rotate(${edits.get(photo).rotation}deg)` }}
              />
              <span>
                {yearsAgo(Number(today.slice(0, 4)) - year)}
                <small>{year}</small>
              </span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}
