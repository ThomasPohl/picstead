/** Presents search results like the whole library, so that timeline and viewer can show them. */

import { type Criteria, type Overview, type Photo, type SearchResult, api } from "./api";
import { PACK_SIZE, type Source } from "./library";

const PAGE = "#search";
const UNKNOWN = ["place", "guess", "date", "conflict"] as const;

export const EMPTY: Criteria = { q: "", area: "", camera: "", media: "", unknown: "", box: "", first: "", last: "", album: "", tag: "", person: "", by: "" };

/** Only what has a value, in a fixed order. Empty if there is nothing to search for. */
export function parameters(criteria: Criteria): string {
  const found = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...criteria, q: criteria.q.trim() })) {
    if (value) found.set(name, value);
  }
  return found.toString();
}

/** The search is part of the address, so it survives a reload and the back button. */
export function searchAddress(criteria = EMPTY): string {
  const found = parameters(criteria);
  return found ? `${PAGE}?${found}` : PAGE;
}

/** The search in an address, or null if it belongs to another page. */
export function criteriaOf(hash: string): Criteria | null {
  if (hash !== PAGE && !hash.startsWith(`${PAGE}?`)) return null;
  const found = new URLSearchParams(hash.slice(PAGE.length + 1));
  const { media, unknown } = Object.fromEntries(found);
  return {
    q: found.get("q") ?? "",
    area: found.get("area") ?? "",
    camera: found.get("camera") ?? "",
    media: media === "image" || media === "video" ? media : "",
    box: found.get("box") ?? "",
    first: found.get("first") ?? "",
    last: found.get("last") ?? "",
    album: found.get("album") ?? "",
    tag: found.get("tag") ?? "",
    person: found.get("person") ?? "",
    by: found.get("by") ?? "",
    unknown: UNKNOWN.find((known) => known === unknown) ?? "",
  };
}

export interface Found {
  months: Overview["months"];
  source: Source;
}

export function arrange({ run, photos }: Omit<SearchResult, "total">): Found {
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
