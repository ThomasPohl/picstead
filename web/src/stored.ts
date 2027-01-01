/** What the app itself has to know about answers stored on the device, see offline.ts */

/** Set on these answers. Its value is the time at which they were stored. */
export const STORED = "X-Picstead-Stored";
export const DATA = "picstead-data";

/** Called when somebody signs in or out. The next person must not see these photos. */
export async function forget(storage: CacheStorage | undefined = globalThis.caches): Promise<void> {
  await storage?.delete(DATA).catch(() => false);
}
