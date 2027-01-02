/** What people changed by hand. Shown at once, while the service still saves it. */

import { type AlbumChange, ApiError, type CaptionRequest, type CameraOwner, type CameraRequest, type DateRequest, type Edit, type EditField, MOST_PHOTOS, type MeterEntry, type MeterRequest, type NewPlace, type PeopleRequest, type PhotographerRequest, type PlaceRequest, type TakenSource, api } from "./api";

export const UNCHANGED: Edit = { favorite: 0, rotation: 0 };
const ATTEMPTS = 3;
const RETRY_AFTER = 1500;

export class Edits {
  private saved = new Map<string, Edit>();
  /** Values that are not confirmed yet, by photo and field */
  private pending = new Map<string, { value: number }>();
  private queue: Promise<void> = Promise.resolve();
  private saves = 0;
  /** Grows with every change of an album, and of tags where a page may show them */
  collectionVersion = 0;
  private listeners = new Set<() => void>();

  get(photo: string): Edit {
    const saved = this.saved.get(photo) ?? UNCHANGED;
    if (!this.pending.size) return saved;
    return {
      favorite: this.pending.get(`${photo} favorite`)?.value ?? saved.favorite,
      rotation: this.pending.get(`${photo} rotation`)?.value ?? saved.rotation,
    };
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  async load(): Promise<void> {
    for (;;) {
      const before = this.saves;
      const loaded = await api.edits();
      // Something was saved meanwhile, so the answer may already be outdated.
      if (before !== this.saves) continue;
      this.saved = new Map(
        Object.entries(loaded).map(([photo, edit]) => [photo, { ...UNCHANGED, ...edit }]),
      );
      this.notify();
      return;
    }
  }

  /** Rejects if the change could not be saved. It is taken back in that case. */
  change(photo: string, field: EditField, value: number, lastCopy = false): Promise<void> {
    return this.apply([photo], field, value, (id) =>
      api.change({ id, photo, field, value, ...(lastCopy ? { last_copy: true } : {}) }),
    );
  }

  /** The same change for many photos. If it fails, some of them may have changed. */
  async changeMany(photos: string[], field: EditField, value: number): Promise<void> {
    await Promise.all(
      chunks(photos).map((part) =>
        this.apply(part, field, value, (id) => api.changeMany({ id, photos: part, field, value })),
      ),
    );
  }

  /** Changes an album made by hand. Pages that show albums load them again. */
  async changeAlbum(
    album: string,
    action: AlbumChange["action"],
    { name, photos = [] }: { name?: string; photos?: string[] } = {},
  ): Promise<void> {
    const parts = photos.length ? chunks(photos) : [[]];
    try {
      for (const [index, part] of parts.entries()) {
        // Only the first part can create the album.
        const step: Omit<AlbumChange, "id"> = {
          action: index && action === "create" ? "add" : action,
          ...(name !== undefined && !index ? { name } : {}),
          ...(part.length ? { photos: part } : {}),
        };
        await this.enqueue((id) => api.changeAlbum(album, { id, ...step }));
      }
    } finally {
      this.collectionsChanged();
    }
  }

  /**
   * Adds or removes a tag. Returns the photos that really changed. Pages with search results
   * only notice after collectionsChanged, so that they do not close an open photo.
   */
  async changeTag(photos: string[], tag: string, present: boolean): Promise<string[]> {
    const changed: string[] = [];
    for (const part of chunks(photos)) {
      await this.enqueue(async (id) => {
        changed.push(...(await api.changeTag({ id, photos: part, tag, present })));
      });
    }
    return changed;
  }

  /** Returns how to take it back. As with tags, pages only notice after collectionsChanged. */
  async changePeople(change: PeopleRequest): Promise<() => Promise<void>> {
    let parts = [change];
    if ("photos" in change) parts = chunks(change.photos).map((photos) => ({ ...change, photos }));
    else if ("faces" in change) parts = chunks(change.faces).map((faces) => ({ ...change, faces }));
    const done: string[] = [];
    const save = (body: PeopleRequest) =>
      this.enqueue(async (id) => {
        await api.changePeople({ id, ...body });
        done.push(id);
      });
    for (const part of parts) await save(part);
    return async () => {
      for (const id of [...done].reverse()) await save({ undo: id });
    };
  }

  /** Returns how to take it back. As with tags, pages only notice after collectionsChanged. */
  async changePhotographer(photos: string[], name: string | null): Promise<() => Promise<void>> {
    const done: string[] = [];
    const save = (body: PhotographerRequest) =>
      this.enqueue(async (id) => {
        await api.changePhotographer({ id, ...body });
        done.push(id);
      });
    for (const part of chunks(photos)) await save({ photos: part, name });
    return async () => {
      for (const id of [...done].reverse()) await save({ undo: id });
    };
  }

  /** Sets the town of photos, null removes it. Returns how to take it back. */
  async changePlace(photos: string[], place: number | NewPlace | null): Promise<() => Promise<void>> {
    const done: string[] = [];
    const save = (body: PlaceRequest) =>
      this.enqueue(async (id) => {
        await api.changePlace({ id, ...body });
        done.push(id);
      });
    for (const part of chunks(photos)) {
      await save(place && typeof place === "object" ? { photos: part, new: place } : { photos: part, town: place });
    }
    return async () => {
      for (const id of [...done].reverse()) await save({ undo: id });
    };
  }

  /** Moves photos and their copies to another area. */
  async changeArea(
    photos: string[],
    area: string,
  ): Promise<{ changed: number; undo: () => Promise<void> }> {
    const done: string[] = [];
    let changed = 0;
    const save = (body: { photos: string[]; area: string } | { undo: string }) =>
      this.enqueue(async (id) => {
        changed += await api.changeArea({ id, ...body });
        done.push(id);
      });
    for (const part of chunks(photos)) await save({ photos: part, area });
    return {
      changed,
      undo: async () => {
        for (const id of [...done].reverse()) await save({ undo: id });
      },
    };
  }

  /** Replaces the owners of a camera. Returns how to take it back. */
  async changeCamera(camera: string, owners: CameraOwner[]): Promise<() => Promise<void>> {
    let done = "";
    const save = async (body: CameraRequest) => {
      await this.enqueue(async (id) => {
        await api.changeCamera({ id, ...body });
        done = id;
      });
      this.collectionsChanged();
    };
    await save({ camera, owners });
    return () => save({ undo: done });
  }

  /** Writes a caption, null removes it. Returns how to take it back. */
  async changeCaption(photo: string, text: string | null): Promise<() => Promise<void>> {
    let done = "";
    const save = (body: CaptionRequest) =>
      this.enqueue(async (id) => {
        await api.changeCaption({ id, ...body });
        done = id;
      });
    await save({ photo, text });
    return () => save({ undo: done });
  }

  /** Enters what a photo of a meter shows. Returns how to take it back. */
  async changeMeter(photo: string, entry: MeterEntry | null): Promise<() => Promise<void>> {
    let done = "";
    const save = async (body: MeterRequest) => {
      await this.enqueue(async (id) => {
        await api.changeMeter({ id, ...body });
        done = id;
      });
      this.collectionsChanged();
    };
    await save({ photo, entry });
    return () => save({ undo: done });
  }

  collectionsChanged() {
    this.collectionVersion++;
    this.notify();
  }

  /** Changes when photos were taken. If it fails, some of them may have changed. */
  async changeDates(
    photos: string[],
    change: { value: string } | { source: TakenSource } | { shift: number } | { reset: true },
  ): Promise<{ changed: number; undo: () => Promise<void> }> {
    const done: string[] = [];
    let changed = 0;
    const save = (body: DateRequest) =>
      this.enqueue(async (id) => {
        changed += await api.changeDates({ id, ...body });
        done.push(id);
      });
    for (const part of chunks(photos)) await save({ photos: part, ...change });
    return {
      changed,
      undo: async () => {
        for (const id of [...done].reverse()) await save({ undo: id });
      },
    };
  }

  private apply(
    photos: string[],
    field: EditField,
    value: number,
    request: (id: string) => Promise<void>,
  ): Promise<void> {
    const entry = { value };
    for (const photo of photos) this.pending.set(`${photo} ${field}`, entry);
    this.notify();
    return this.enqueue(async (id) => {
      await request(id);
      this.saves++;
      if (field === "favorite" || field === "rotation") {
        for (const photo of photos) {
          this.saved.set(photo, { ...(this.saved.get(photo) ?? UNCHANGED), [field]: value });
        }
      }
    }).finally(() => {
      for (const photo of photos) {
        // A later change of the same field may already wait.
        const key = `${photo} ${field}`;
        if (this.pending.get(key) === entry) this.pending.delete(key);
      }
      this.notify();
    });
  }

  /** One after the other, so that the service receives them in the right order. */
  private enqueue(request: (id: string) => Promise<void>): Promise<void> {
    const result = this.queue.then(() => send(request));
    this.queue = result.catch(() => {});
    return result;
  }

  /** Resolves when all changes so far were sent, whether that worked or not. */
  settled(): Promise<void> {
    return this.queue;
  }

  private notify() {
    for (const listener of this.listeners) listener();
  }
}

/** Also for faces, whose limit is the same */
function chunks(photos: string[]): string[][] {
  const parts: string[][] = [];
  for (let start = 0; start < photos.length; start += MOST_PHOTOS) {
    parts.push(photos.slice(start, start + MOST_PHOTOS));
  }
  return parts;
}

/** 32 hexadecimal digits */
export function randomId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function send(request: (id: string) => Promise<void>): Promise<void> {
  // The same number in every attempt: the service ignores what it already knows.
  const id = randomId();
  for (let attempt = 1; ; attempt++) {
    try {
      return await request(id);
    } catch (error) {
      const temporary = error instanceof ApiError && (error.status === 0 || error.status >= 500);
      if (!temporary || attempt === ATTEMPTS) throw error;
      await new Promise((resolve) => setTimeout(resolve, RETRY_AFTER));
    }
  }
}
