/** What people changed by hand. Shown at once, while the service still saves it. */

import { ApiError, type Edit, type EditField, api } from "./api";

export const UNCHANGED: Edit = { favorite: 0, rotation: 0 };
const ATTEMPTS = 3;
const RETRY_AFTER = 1500;

export class Edits {
  private saved = new Map<string, Edit>();
  /** Values that are not confirmed yet, by photo and field */
  private pending = new Map<string, { value: number }>();
  private queue: Promise<void> = Promise.resolve();
  private saves = 0;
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
  change(photo: string, field: EditField, value: number): Promise<void> {
    const key = `${photo} ${field}`;
    const entry = { value };
    this.pending.set(key, entry);
    this.notify();
    // One after the other, so that the service receives them in the right order.
    const result = this.queue.then(async () => {
      try {
        await send(photo, field, value);
        this.saves++;
        if (field === "favorite" || field === "rotation") {
          this.saved.set(photo, { ...(this.saved.get(photo) ?? UNCHANGED), [field]: value });
        }
      } finally {
        // A later change of the same field may already wait.
        if (this.pending.get(key) === entry) this.pending.delete(key);
        this.notify();
      }
    });
    this.queue = result.catch(() => {});
    return result;
  }

  private notify() {
    for (const listener of this.listeners) listener();
  }
}

async function send(photo: string, field: EditField, value: number): Promise<void> {
  // The same number in every attempt: the service ignores what it already knows.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const id = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  for (let attempt = 1; ; attempt++) {
    try {
      return await api.change({ id, photo, field, value });
    } catch (error) {
      const temporary = error instanceof ApiError && (error.status === 0 || error.status >= 500);
      if (!temporary || attempt === ATTEMPTS) throw error;
      await new Promise((resolve) => setTimeout(resolve, RETRY_AFTER));
    }
  }
}
