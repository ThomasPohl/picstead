/** Loads years and tile packs on demand and forgets tiles that are far away. */

import { ApiError, type Year } from "./api";

export const PACK_SIZE = 100;
const PARALLEL = 4;
const KEEP_PACKS = 40;
const RETRY_AFTER = 3000;

/** One pack of tiles: month and number within the month. */
export interface PackKey {
  month: string;
  number: number;
}

const yearOf = (month: string) => month.slice(0, 4);
const nameOf = ({ month, number }: PackKey) => `${month}/${number}`;

/** Splits a pack: every tile follows its length as a 32-bit number. */
export function unpack(data: ArrayBuffer): (Blob | null)[] {
  const view = new DataView(data);
  const tiles: (Blob | null)[] = [];
  for (let position = 0; position < data.byteLength; ) {
    const length = view.getUint32(position);
    const start = position + 4;
    position = start + length;
    tiles.push(length ? new Blob([data.slice(start, position)], { type: "image/jpeg" }) : null);
  }
  return tiles;
}

/** Where years and packs come from: the service or the result of a search. */
export interface Source {
  year: (year: string, signal: AbortSignal) => Promise<Year>;
  pack: (
    month: string,
    number: number,
    version: string,
    signal: AbortSignal,
  ) => Promise<ArrayBuffer>;
}

export interface Listener {
  changed: () => void;
  /** The service has a newer index. This library is useless from now on. */
  outdated: () => void;
  failed: (error: ApiError) => void;
}

export class Library {
  private years = new Map<string, Year>();
  /** Least recently needed first */
  private packs = new Map<string, (string | null)[]>();
  private loading = new Map<string, AbortController>();
  private wanted: PackKey[] = [];
  private retry: ReturnType<typeof setTimeout> | undefined;
  private closed = false;

  constructor(
    private readonly run: string,
    private readonly source: Source,
    private readonly listener: Listener,
  ) {}

  photo(month: string, index: number) {
    return this.years.get(yearOf(month))?.photos[index];
  }

  tile(month: string, index: number): string | null | undefined {
    const number = Math.floor(index / PACK_SIZE);
    return this.packs.get(nameOf({ month, number }))?.[index % PACK_SIZE];
  }

  /** Declares what is needed now, most urgent first. Everything else is cancelled. */
  want(keys: PackKey[]) {
    if (this.closed) return;
    this.wanted = keys;
    const needed = new Set(keys.flatMap((key) => [nameOf(key), yearOf(key.month)]));
    for (const [name, controller] of this.loading) {
      if (!needed.has(name)) {
        controller.abort();
        this.loading.delete(name);
      }
    }
    for (const key of keys) {
      const pack = this.packs.get(nameOf(key));
      if (pack) {
        this.packs.delete(nameOf(key));
        this.packs.set(nameOf(key), pack);
      }
    }
    for (const [name, tiles] of this.packs) {
      if (this.packs.size <= KEEP_PACKS || needed.has(name)) break;
      this.drop(name, tiles);
    }
    this.next();
  }

  close() {
    this.closed = true;
    clearTimeout(this.retry);
    for (const controller of this.loading.values()) controller.abort();
    this.loading.clear();
    for (const [name, tiles] of this.packs) this.drop(name, tiles);
  }

  private drop(name: string, tiles: (string | null)[]) {
    for (const url of tiles) if (url) URL.revokeObjectURL(url);
    this.packs.delete(name);
  }

  private next() {
    for (const key of this.wanted) {
      if (this.closed || this.retry || this.loading.size >= PARALLEL) return;
      const year = this.years.get(yearOf(key.month));
      if (!year) {
        this.load(yearOf(key.month), async (signal) => {
          const loaded = await this.source.year(yearOf(key.month), signal);
          if (loaded.run !== this.run) throw new ApiError(409);
          return () => this.years.set(yearOf(key.month), loaded);
        });
      } else if (!this.packs.has(nameOf(key))) {
        const version = year.packs[key.month]?.[key.number];
        if (!version) continue;
        this.load(nameOf(key), async (signal) => {
          const tiles = unpack(await this.source.pack(key.month, key.number, version, signal));
          const urls = () => tiles.map((tile) => tile && URL.createObjectURL(tile));
          return () => this.packs.set(nameOf(key), urls());
        });
      }
    }
  }

  private async load(name: string, task: (signal: AbortSignal) => Promise<() => void>) {
    if (this.loading.has(name)) return;
    const controller = new AbortController();
    this.loading.set(name, controller);
    try {
      const store = await task(controller.signal);
      if (controller.signal.aborted) return;
      store();
      this.loading.delete(name);
      this.listener.changed();
      this.next();
    } catch (error) {
      if (controller.signal.aborted) return;
      this.loading.delete(name);
      this.fail(error instanceof ApiError ? error : new ApiError(0));
    }
  }

  private fail(error: ApiError) {
    if (error.status === 409) {
      this.close();
      this.listener.outdated();
    } else if (error.status === 401) {
      this.close();
      this.listener.failed(error);
    } else if (!this.retry) {
      // Probably a short network problem. The colors stay visible meanwhile.
      this.retry = setTimeout(() => {
        this.retry = undefined;
        this.next();
      }, RETRY_AFTER);
    }
  }
}
