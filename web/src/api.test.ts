import "./german";
import { afterEach, expect, test, vi } from "vitest";
import { ApiError, UNDATED, api } from "./api";
import {
  deviceName,
  errorText,
  fileSize,
  mediaSummary,
  monthName,
  photoName,
  playTime,
  runSummary,
} from "./format";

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
  expect(mediaSummary({ images: 1, videos: 0 })).toBe("1 Bild");
  expect(mediaSummary({ images: 1200, videos: 2 })).toBe("1.200 Bilder, 2 Videos");
  expect(mediaSummary({ images: 0, videos: 1 })).toBe("1 Video");
});

test("the state of the index is visible", () => {
  expect(runSummary(null)).toContain("Noch kein Index");
  const finished_at = "2027-08-18T01:10:00+00:00";
  expect(runSummary({ id: "1", finished_at, state: "failed" })).toContain("Problem");
});

test("devices get a readable name", () => {
  expect(deviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)")).toBe("iPhone");
  expect(deviceName("<script>")).toBe("Unbekanntes Gerät");
});

test("photos are described for screen readers", () => {
  expect(monthName("2027-03")).toBe("März 2027");
  expect(photoName(["a", UNDATED, "ffffff", 0, 4, 3, null, null, 0, 0, 0])).toBe("Bild, Ohne Datum");
  expect(photoName(["a", "2027-08-03", "ffffff", 0, 4, 3, null, null, 0, 0, 0])).toBe("Bild, 3. August 2027");
  expect(photoName(["a", "2027-08-03T23:59:00", "ffffff", 0, 4, 3, null, null, 0, 0, 0])).toContain("23:59");
  expect(photoName(["a", "2027-08", null, 1, null, null, null, null, 0, 0, 0])).toBe("Video, August 2027");
});

test("a stack is part of the description", () => {
  expect(photoName(["a", "2027-08-03", "ffffff", 0, 4, 3, null, null, 4, 0, 0])).toBe(
    "Bild, 3. August 2027, Stapel mit 4 Bildern",
  );
});

test("lengths and sizes are short", () => {
  expect([0.2, 42, 75, 3605].map(playTime)).toEqual(["0:01", "0:42", "1:15", "1:00:05"]);
  expect([2_900, 2_860_000, 48_200_000].map(fileSize)).toEqual(["2,9 KB", "2,9 MB", "48 MB"]);
});
