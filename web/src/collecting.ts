import type { Album, Photo } from "./api";

/** A page with photos, as far as it offers actions of its own */
export interface Place {
  /** The album whose page this is */
  album?: Album | null | undefined;
  /** The tag that all photos on this page have */
  tag?: string | undefined;
  /** The person that all photos on this page show */
  person?: string | undefined;
}

export interface Chosen {
  photo: Photo;
  /** Where somebody chose it, see placeKey() */
  from: string;
}

/** Chosen photos by number, in the order in which they were chosen */
export type Collected = ReadonlyMap<string, Chosen>;

export function placeKey({ album, tag, person }: Place): string {
  return JSON.stringify([album?.id ?? "", tag ?? "", person ?? ""]);
}

/** Adds all of them, or removes them if all are chosen already. */
export function toggled(old: Collected | null, photos: Photo[], from: string): Collected {
  const next = new Map(old);
  const all = photos.every(([id]) => next.has(id));
  for (const photo of photos) {
    if (all) next.delete(photo[0]);
    else if (!next.has(photo[0])) next.set(photo[0], { photo, from });
  }
  return next;
}

/** Nobody can remove photos from an album that were chosen somewhere else. */
export function toolsFor(collected: Collected, place: Place): Place {
  const key = placeKey(place);
  return [...collected.values()].every(({ from }) => from === key) ? place : {};
}
