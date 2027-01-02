import { beforeEach, expect, test } from "vitest";
import { DATA, Offline, STORED, kindOf } from "./offline";
import * as stored from "./stored";

const HOME = "https://fotos.example.org";
const address = (request: RequestInfo | URL) =>
  new URL(request instanceof Request ? request.url : String(request), HOME).href;

class FakeCache {
  entries = new Map<string, Response>();
  match = async (request: RequestInfo) => this.entries.get(address(request))?.clone();
  put = async (request: RequestInfo, response: Response) =>
    void this.entries.set(address(request), response);
  delete = async (request: RequestInfo) => this.entries.delete(address(request));
  keys = async () => [...this.entries.keys()].map((url) => new Request(url));
  addAll = async (files: string[]) => {
    for (const file of files) await this.put(file, await load(file));
  };
}

const caches = new Map<string, FakeCache>();
const storage = {
  open: async (name: string) => {
    if (!caches.has(name)) caches.set(name, new FakeCache());
    return caches.get(name);
  },
  delete: async (name: string) => caches.delete(name),
} as unknown as CacheStorage;

/** What the service answers by path. Missing ones cannot be reached, "slow" takes too long. */
let service: Record<string, string | number | "slow">;
const load = async (request: RequestInfo | URL): Promise<Response> => {
  const answer = service[new URL(address(request)).pathname];
  if (answer === undefined) throw new TypeError("offline");
  if (answer === "slow") return new Promise(() => {});
  return typeof answer === "number" ? new Response("", { status: answer }) : new Response(answer);
};
const offline = new Offline(storage, load as typeof fetch, 5);
const data = (path: string) => offline.answer("data", new Request(HOME + path));
const overview = (run: string) => JSON.stringify({ run: { id: run } });
const html = (file: string) => `<script src="${file}"></script><link href="/icon.svg">`;

beforeEach(() => {
  caches.clear();
  service = { "/": html("/assets/a.js"), "/assets/a.js": "a", "/icon.svg": "i" };
});

test("app and service worker agree", () => {
  expect([stored.DATA, stored.STORED]).toEqual([DATA, STORED]);
});

test("only answers what works without the service", () => {
  // Pages for guests are not part of the app.
  expect(kindOf("GET", "navigate", "/s/abc")).toBeNull();
  expect(kindOf("GET", "navigate", "/")).toBe("page");
  expect(kindOf("GET", "no-cors", "/assets/a.js")).toBe("file");
  expect(kindOf("GET", "cors", "/api/years/2027")).toBe("data");
  expect(kindOf("GET", "cors", "/api/overview")).toBe("data");
  for (const [method, mode, path] of [
    ["POST", "cors", "/api/overview"],
    ["GET", "navigate", "/api/photos/a/file"],
    ["GET", "no-cors", "/api/photos/a/original"],
    ["GET", "cors", "/api/search"],
    ["GET", "cors", "/api/admin/log"],
  ] as const) {
    expect(kindOf(method, mode, path)).toBeNull();
  }
});

test("opens the app without a connection", async () => {
  await offline.install();
  service = {};
  expect(await (await offline.answer("page", new Request(HOME))).text()).toContain("a.js");
  expect(await (await offline.answer("file", new Request(`${HOME}/assets/a.js`))).text()).toBe("a");
  service = { "/": "slow" };
  expect((await offline.answer("page", new Request(HOME))).ok).toBe(true);
});

test("an update replaces the app and everything stored for it", async () => {
  await offline.install();
  service["/api/overview"] = overview("1");
  await data("/api/overview");
  service["/"] = html("/assets/b.js");
  expect(await (await offline.answer("page", new Request(HOME))).text()).toContain("b.js");
  expect(caches.has(DATA)).toBe(false);
  service = {};
  await expect(offline.answer("file", new Request(`${HOME}/assets/a.js`))).rejects.toThrow();
  expect(await (await offline.answer("page", new Request(HOME))).text()).toContain("b.js");
});

test("shows the last state, and says so", async () => {
  service["/api/overview"] = overview("1");
  service["/api/years/2027"] = "year";
  expect((await data("/api/overview")).headers.get(STORED)).toBeNull();
  await data("/api/years/2027");
  service = {};
  const old = await data("/api/overview");
  expect(await old.json()).toEqual({ run: { id: "1" } });
  expect(Date.parse(old.headers.get(STORED) ?? "")).toBeGreaterThan(0);
  expect(await (await data("/api/years/2027")).text()).toBe("year");
  await expect(data("/api/years/2026")).rejects.toThrow();
});

test("forgets years of another state", async () => {
  service["/api/overview"] = overview("1");
  service["/api/years/2027"] = "year";
  await data("/api/overview");
  await data("/api/years/2027");
  service["/api/overview"] = overview("2");
  await data("/api/overview");
  delete service["/api/years/2027"];
  await expect(data("/api/years/2027")).rejects.toThrow();
});

test("keeps nothing once the session has ended", async () => {
  service["/api/overview"] = overview("1");
  await data("/api/overview");
  service["/api/overview"] = 503;
  expect((await data("/api/overview")).status).toBe(503);
  expect(caches.has(DATA)).toBe(true);
  service["/api/overview"] = 401;
  expect((await data("/api/overview")).status).toBe(401);
  service = {};
  await expect(data("/api/overview")).rejects.toThrow();

  service["/api/overview"] = overview("1");
  await data("/api/overview");
  await stored.forget(storage);
  service = {};
  await expect(data("/api/overview")).rejects.toThrow();
});
