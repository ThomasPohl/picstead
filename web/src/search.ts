/** Presents search results like the whole library, so that timeline and viewer can show them. */

import { type Overview, type Photo, type SearchResult, api } from "./api";
import { PACK_SIZE, type Source } from "./library";

const PAGE = "#suche";

/** The query is part of the address, so it survives a reload and the back button. */
export function searchAddress(query = ""): string {
  return query ? `${PAGE}/${encodeURIComponent(query)}` : PAGE;
}

/** The query in an address, or null if it belongs to another page. */
export function queryOf(hash: string): string | null {
  if (hash !== PAGE && !hash.startsWith(`${PAGE}/`)) return null;
  try {
    return decodeURIComponent(hash.slice(PAGE.length + 1));
  } catch {
    return ""; // a damaged link
  }
}

export interface Found {
  months: Overview["months"];
  source: Source;
}

export function arrange({ run, photos }: SearchResult): Found {
  const byMonth = new Map<string, Photo[]>();
  for (const photo of photos) {
    const month = photo[1].slice(0, 7);
    const others = byMonth.get(month);
    if (others) others.push(photo);
    else byMonth.set(month, [photo]);
  }
  return {
    months: [...byMonth].map(([month, { length }]) => [month, length]),
    source: {
      year: async (year) => {
        const months = [...byMonth].filter(([month]) => month.startsWith(year));
        return {
          run,
          photos: months.flatMap(([, list]) => list),
          // The address of these packs contains the photos, so they need no version.
          packs: Object.fromEntries(
            months.map(([month, list]) => [
              month,
              Array<string>(Math.ceil(list.length / PACK_SIZE)).fill("found"),
            ]),
          ),
        };
      },
      pack: (month, number, _version, signal) => {
        const list = byMonth.get(month) ?? [];
        const part = list.slice(number * PACK_SIZE, (number + 1) * PACK_SIZE);
        return api.tiles(run, part.map(([id]) => id), signal);
      },
    },
  };
}
