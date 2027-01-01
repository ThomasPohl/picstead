/**
 * Keeps the app itself and the last known timeline on the device, so that it opens without a
 * connection, for example without the VPN. Runs in the service worker, see sw.ts.
 *
 * Only what describes the photos is stored here. Tiles and previews are in the cache of the
 * browser anyway, because their addresses never change their content.
 */

// The same as in stored.ts. The service worker has to be a single file without imports.
export const STORED = "X-Picstead-Stored";
export const DATA = "picstead-data";
const SHELL = "picstead-app";
const PAGE = "/";
/** After this time, an old answer is better than none. */
const PATIENCE = 4000;

type Kind = "page" | "file" | "data";

/** What to do with a request. Everything else goes straight to the service. */
export function kindOf(method: string, mode: string, path: string): Kind | null {
  if (method !== "GET") return null;
  if (mode === "navigate") return path === PAGE ? "page" : null;
  if (/^\/assets\/|^\/((?:fav)?icon\.svg|apple-touch-icon\.png|manifest\.webmanifest)$/.test(path)) return "file";
  return /^\/api\/(overview|edits|years\/\d{4})$/.test(path) ? "data" : null;
}

export class Offline {
  constructor(
    private readonly storage: CacheStorage,
    private readonly load: typeof fetch,
    private readonly patience = PATIENCE,
  ) {}

  /** Stores the app before it is needed for the first time. */
  async install(): Promise<void> {
    const page = await this.load(PAGE, { cache: "no-cache" });
    if (!page.ok) throw new Error("The app cannot be loaded");
    const files = [...(await page.clone().text()).matchAll(/(?:src|href)="(\/[^"]+)"/g)].map(
      ([, address]) => address ?? "",
    );
    const shell = await this.storage.open(SHELL);
    await shell.addAll(files);
    await shell.put(PAGE, page);
  }

  answer(kind: Kind, request: Request): Promise<Response> {
    if (kind === "page") return this.page();
    return kind === "file" ? this.file(request) : this.data(request);
  }

  private async page(): Promise<Response> {
    const shell = await this.storage.open(SHELL);
    const known = await shell.match(PAGE);
    const fresh = this.load(PAGE, { cache: "no-cache" });
    const answer = await this.inTime(fresh, known);
    // A later answer is ignored: the old page still needs its files.
    if (answer === known || !answer.ok) return answer;
    const text = await answer.clone().text();
    if (known && text !== (await known.text())) {
      // Picstead was updated. What is stored may not fit to it.
      await Promise.all([this.storage.delete(SHELL), this.storage.delete(DATA)]);
    }
    await (await this.storage.open(SHELL)).put(PAGE, answer.clone());
    return answer;
  }

  /** Files have a new name whenever they change, except the icons, which rarely matter. */
  private async file(request: Request): Promise<Response> {
    const shell = await this.storage.open(SHELL);
    const known = await shell.match(request);
    if (known) return known;
    const answer = await this.load(request);
    if (answer.ok) await shell.put(request, answer.clone());
    return answer;
  }

  private async data(request: Request): Promise<Response> {
    const data = await this.storage.open(DATA);
    const known = await data.match(request);
    const answer = await this.inTime(this.load(request), known);
    if (answer === known) return known;
    // The session has ended, maybe because somebody lost this device.
    if (answer.status === 401) await this.storage.delete(DATA);
    if (answer.ok) await this.keep(data, request, answer.clone());
    return answer;
  }

  private async keep(data: Cache, request: Request, answer: Response): Promise<void> {
    const text = await answer.text();
    if (new URL(request.url).pathname === "/api/overview") {
      const old = await data.match(request);
      const run = async (body: string) => JSON.parse(body).run?.id;
      if (old && (await run(await old.text())) !== (await run(text))) {
        // These years belong to another state of the index.
        for (const key of await data.keys()) {
          if (new URL(key.url).pathname.startsWith("/api/years/")) await data.delete(key);
        }
      }
    }
    const headers = new Headers(answer.headers);
    headers.set(STORED, new Date().toISOString());
    await data.put(request, new Response(text, { headers }));
  }

  /** The stored answer if the service cannot be reached or takes too long */
  private async inTime(fresh: Promise<Response>, known: Response | undefined): Promise<Response> {
    if (!known) return fresh;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<Response>((done) => {
      timer = setTimeout(() => done(known), this.patience);
    });
    try {
      return await Promise.race([fresh.catch(() => known), late]);
    } finally {
      clearTimeout(timer);
    }
  }
}
