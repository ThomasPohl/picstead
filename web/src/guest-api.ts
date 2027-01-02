/** What guests get, see backend/src/picstead/service/guests.py. Accounts do not exist here. */

export interface GuestPhoto {
  name: string;
  size: [width: number, height: number];
  color: string;
  /** Only if whoever shared the album has chosen it */
  date?: string | null;
  text?: string | null;
}

export interface GuestAlbum {
  name: string;
  until: string;
  photos: GuestPhoto[];
}

export type Answer<T> =
  | { state: "ok"; value: T }
  | { state: "gone" | "locked" | "failed" }
  | { state: "wait"; seconds: number };

async function ask<T>(address: string, init?: RequestInit): Promise<Answer<T>> {
  try {
    const answer = await fetch(address, init);
    if (answer.ok) return { state: "ok", value: (await answer.json()) as T };
    if (answer.status === 404) return { state: "gone" };
    if (answer.status === 401) return { state: "locked" };
    if (answer.status === 429) return { state: "wait", seconds: Number(answer.headers.get("Retry-After")) || 30 };
  } catch {
    // No connection
  }
  return { state: "failed" };
}

const withKey = (key: string) => (key ? `?key=${encodeURIComponent(key)}` : "");

export const loadAlbum = (address: string, key: string) =>
  ask<GuestAlbum>(`${address}/album${withKey(key)}`);

export const sendPassword = (address: string, password: string) =>
  ask<{ key: string }>(`${address}/open`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });

export const imageAddress = (address: string, key: string, name: string, small = false) =>
  `${address}/${name}${small ? "-small" : ""}.jpg${withKey(key)}`;
