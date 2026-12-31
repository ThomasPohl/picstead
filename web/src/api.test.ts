import { afterEach, expect, test, vi } from "vitest";
import { ApiError, api } from "./api";
import { deviceName, errorText, runSummary, yearSummary } from "./format";

afterEach(() => vi.unstubAllGlobals());

function answer(response: Response | Error) {
  const fetch = vi.fn(async (_url: string, _options: RequestInit) => {
    if (response instanceof Error) throw response;
    return response;
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

test("every request carries the guard header", async () => {
  const fetch = answer(new Response(null, { status: 204 }));
  await api.signIn("anna", "secret");
  expect(fetch.mock.calls[0]?.[1].headers).toMatchObject({ "X-Picstead": "1" });
});

test("too many attempts tell how long to wait", async () => {
  answer(new Response("{}", { status: 429, headers: { "Retry-After": "12" } }));
  const error = await api.signIn("anna", "secret").catch((reason: unknown) => reason);
  expect(errorText(error)).toBe("Zu viele Versuche. Bitte 12 Sekunden warten.");
});

test("an unreachable service is not reported as a wrong password", async () => {
  answer(new TypeError("network"));
  const error = await api.overview().catch((reason: unknown) => reason);
  expect(error).toBeInstanceOf(ApiError);
  expect(errorText(error)).toContain("nicht erreichbar");
});

test("counts read naturally", () => {
  expect(yearSummary({ year: "2027", images: 1, videos: 0 })).toBe("1 Bild");
  expect(yearSummary({ year: "2027", images: 1200, videos: 2 })).toBe("1.200 Bilder, 2 Videos");
  expect(yearSummary({ year: "2027", images: 0, videos: 1 })).toBe("1 Video");
});

test("the state of the index is visible", () => {
  expect(runSummary(null)).toContain("Noch kein Lauf");
  const finished_at = "2027-08-18T01:10:00+00:00";
  expect(runSummary({ finished_at, state: "failed" })).toContain("Problem");
});

test("devices get a readable name", () => {
  expect(deviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)")).toBe("iPhone");
  expect(deviceName("<script>")).toBe("Unbekanntes Gerät");
});
