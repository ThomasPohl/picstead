import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { ApiError, type Theme, api } from "./api";
import { collageAddress, themeName } from "./collage";
import { useEdits } from "./edits-hook";
import { localDate, yearsAgo } from "./format";
import { PACK_SIZE, unpack } from "./library";
import { EMPTY, searchAddress } from "./search";
import { t } from "./i18n";

export interface Memory {
  year: number;
  photo: string;
  /** Address of the tile */
  url: string;
}

interface Highlight extends Theme {
  /** Photos with the addresses of their tiles */
  tiles: [photo: string, url: string][];
}

/** Tiles on a card */
const ON_CARD = 4;

interface Loaded {
  /** Such as "2027-08-03" */
  today: string;
  list: Memory[];
  cards: Highlight[];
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
      const [{ run, years }, { cards }] = await Promise.all([
        api.memories(today, controller.signal),
        api.highlights(today, controller.signal),
      ]);
      const ids = [
        ...new Set([
          ...years.map(({ photo }) => photo),
          ...cards.flatMap(({ photos }) => photos.slice(0, ON_CARD)),
        ]),
      ];
      const tiles = new Map<string, string>();
      for (let start = 0; start < ids.length; start += PACK_SIZE) {
        const part = ids.slice(start, start + PACK_SIZE);
        const pack = unpack(await api.tiles(run, part, controller.signal));
        if (controller.signal.aborted) return;
        part.forEach((photo, index) => {
          const tile = pack[index];
          if (!tile) return;
          const url = URL.createObjectURL(tile);
          urls.push(url);
          tiles.set(photo, url);
        });
      }
      setLoaded({
        today,
        list: years.flatMap((entry) => {
          const url = tiles.get(entry.photo);
          return url ? [{ ...entry, url }] : [];
        }),
        cards: cards.map(({ photos, ...theme }) => ({
          ...theme,
          tiles: photos
            .slice(0, ON_CARD)
            .map((photo): [string, string] => [photo, tiles.get(photo) ?? ""]),
        })),
      });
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
export function Memories({ today, list, cards }: Loaded) {
  const edits = useEdits();
  const strip = useRef<HTMLElement>(null);
  const [, month, day] = today.split("-");

  // Arrives after the timeline. What someone is looking at must not move away.
  const early = useRef(window.scrollY === 0);
  useLayoutEffect(() => {
    if (!early.current) window.scrollBy(0, strip.current?.offsetHeight ?? 0);
  }, []);

  return (
    <section ref={strip} class="memories" aria-label={t("For you")}>
      <h2>{t("For you")}</h2>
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
                <small>{t("On this day")} {year}</small>
              </span>
            </a>
          </li>
        ))}
        {cards.map((card) => (
          <li key={card.theme}>
            <a href={collageAddress(card.theme)}>
              <div class="four">
                {card.tiles.map(([photo, url]) => (
                  <img
                    key={photo}
                    src={url}
                    alt=""
                    draggable={false}
                    style={{ transform: `rotate(${edits.get(photo).rotation}deg)` }}
                  />
                ))}
              </div>
              <span>
                {themeName(card)}
                <small>
                  {card.first
                    ? yearsAgo(Number(today.slice(0, 4)) - Number(card.first.slice(0, 4)))
                    : t("Collage")}
                </small>
              </span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}
