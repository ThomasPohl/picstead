/** The order of a slideshow. It goes on without end, so every step has a photo. */

import { UNDATED } from "./api";
import type { Layout, Position } from "./layout";

export const ORDERS = ["oldest", "newest", "random"] as const;
export type Order = (typeof ORDERS)[number];
export const SECONDS = [3, 5, 10, 20, 60] as const;

export interface Settings {
  order: Order;
  seconds: number;
  /** Whether videos are heard */
  sound: boolean;
}

const DEFAULTS: Settings = { order: "oldest", seconds: 5, sound: false };
const STORAGE_KEY = "picstead-slideshow";

export function storedSettings(): Settings {
  try {
    return readSettings(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}"));
  } catch {
    return DEFAULTS; // private mode
  }
}

export function storeSettings(settings: Settings) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Private mode: the next slideshow starts with the defaults again.
  }
}

/** An older version may have stored something else. */
export function readSettings(stored: Partial<Settings> | null): Settings {
  const { order, seconds, sound } = stored ?? {};
  return {
    order: ORDERS.find((known) => known === order) ?? DEFAULTS.order,
    seconds: SECONDS.find((known) => known === seconds) ?? DEFAULTS.seconds,
    sound: sound === true,
  };
}

/** All photos in the order of the slideshow, as numbers from the top of the timeline */
export function sequence(layout: Layout, order: Order, random: () => number = Math.random): Uint32Array {
  const places = new Uint32Array(totalOf(layout)).map((_, place) => place);
  if (order === "random") {
    for (let last = places.length - 1; last > 0; last--) {
      const other = Math.floor(random() * (last + 1));
      [places[last], places[other]] = [places[other] ?? 0, places[last] ?? 0];
    }
  }
  if (order !== "oldest") return places;
  // Photos without a date are at the bottom, but they are not the oldest.
  const dated = layout.sections.reduce((sum, { month, count }) => (month === UNDATED ? sum : sum + count), 0);
  places.subarray(0, dated).reverse();
  return places;
}

export function positionAt({ sections }: Layout, place: number): Position | null {
  let left = place;
  for (const { month, count } of sections) {
    if (left < count) return { month, index: left };
    left -= count;
  }
  return null;
}

export function placeOf({ sections }: Layout, { month, index }: Position): number {
  let before = 0;
  for (const section of sections) {
    if (section.month === month) return before + index;
    before += section.count;
  }
  return 0;
}

export function totalOf({ sections }: Layout): number {
  return sections.reduce((sum, { count }) => sum + count, 0);
}
