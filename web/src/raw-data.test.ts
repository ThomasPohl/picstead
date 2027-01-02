import { expect, test } from "vitest";
import type { RawFace } from "./api";
import { frameText, rawRows } from "./raw-data";

const face: RawFace = {
  id: "a-1000-2000",
  name: "Anna",
  namedBy: "group",
  box: [10, 20, 30, 40.25],
  score: 0.934,
  size: 154,
  group: { number: 17, name: "Anna", photos: 82 },
  likeness: 0.714,
  near: [
    { number: 4, name: "Ben", photos: 120, likeness: 0.38 },
    { number: 9, name: null, photos: 1, likeness: 0.1 },
  ],
};

test("explains a face", () => {
  expect(frameText(face, 0)).toBe("1 · Anna · 0.71");
  const rows = Object.fromEntries(rawRows(face));
  expect(rows.Name).toEqual(["Anna", "By hand, for the whole group"]);
  expect(rows["Certainty that it is a face"]).toEqual(["0.93"]);
  expect(rows.Group).toEqual(["No. 17, 82 photos"]);
  expect(rows["Most similar other groups"]).toEqual([
    "0.38 · Ben · No. 4, 120 photos",
    "0.10 · No name · No. 9, 1 photo",
  ]);
});

test("explains faces without names and groups", () => {
  const alone: RawFace = { ...face, name: null, namedBy: null, group: null, likeness: null, near: [] };
  expect(frameText(alone, 1)).toBe("2");
  const rows = Object.fromEntries(rawRows(alone));
  expect(rows.Name).toEqual(["No name"]);
  expect(rows["Similarity to its group"]).toEqual(["Nothing to compare with"]);
  expect(rows["Most similar other groups"]).toEqual(["None"]);
  expect(Object.fromEntries(rawRows({ ...alone, namedBy: "face" })).Name?.[0]).toBe("Nobody to remember");
});
