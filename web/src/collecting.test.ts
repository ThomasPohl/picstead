import { expect, test } from "vitest";
import type { Photo } from "./api";
import { placeKey, toggled, toolsFor } from "./collecting";

const photo = (id: string) => [id, "2027-01-01"] as unknown as Photo;
const album = { tag: "Garten" };

test("choosing photos on several pages", () => {
  const first = toggled(null, [photo("1"), photo("2")], placeKey(album));
  const second = toggled(first, [photo("2"), photo("3")], placeKey({}));
  expect([...second.keys()]).toEqual(["1", "2", "3"]);
  // All of them are chosen already.
  expect([...toggled(second, [photo("1"), photo("3")], placeKey({})).keys()]).toEqual(["2"]);
  expect([...first.keys()]).toEqual(["1", "2"]);
});

test("tools of a page only count for photos from it", () => {
  const here = toggled(null, [photo("1")], placeKey(album));
  expect(toolsFor(here, album)).toBe(album);
  expect(toolsFor(toggled(here, [photo("2")], placeKey({})), album)).toEqual({});
  expect(toolsFor(here, { tag: "Haus" })).toEqual({});
});
