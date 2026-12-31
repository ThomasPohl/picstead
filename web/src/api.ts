/** Typed access to the Picstead service. */

export interface YearCount {
  year: string;
  images: number;
  videos: number;
}

export interface Overview {
  user: string;
  areas: { id: string; name: string; years: YearCount[] }[];
  /** null until the first nightly run has finished */
  run: { finished_at: string; state: "ok" | "partial" | "failed" } | null;
}

export interface Device {
  id: string;
  device: string;
  created_at: string;
  last_seen: string;
  current: boolean;
}

/** Status 0 means that the service could not be reached. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly retryAfter = 0,
  ) {
    super(`Request failed with status ${status}`);
  }
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method,
      // The service refuses changes without this header, see backend/service/app.py.
      headers: { "X-Picstead": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
  } catch {
    throw new ApiError(0);
  }
  if (!response.ok) {
    throw new ApiError(response.status, Number(response.headers.get("Retry-After")) || 0);
  }
  return response;
}

export const api = {
  signIn: async (name: string, password: string): Promise<void> => {
    await request("POST", "session", { name, password });
  },
  signOut: async (): Promise<void> => {
    await request("DELETE", "session");
  },
  overview: async (): Promise<Overview> => (await request("GET", "overview")).json(),
  devices: async (): Promise<Device[]> => (await request("GET", "devices")).json(),
  revoke: async (id: string): Promise<void> => {
    await request("DELETE", `devices/${encodeURIComponent(id)}`);
  },
};
