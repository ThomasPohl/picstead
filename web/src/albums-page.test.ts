import { expect, test } from "vitest";
import { byYear, matching } from "./albums-page";
import type { Album } from "./api";

const album = (name: string, date: string | null): Album => ({
  id: name,
  name,
  area: "a",
  folder: name,
  date,
  photos: 1,
  cover: "x",
});
const albums = [album("Urlaub Hallstatt", "2027-08-02"), album("Zoo", "2027"), album("Alt", null)];

test("albums are found by name and date", () => {
  const names = (text: string) => matching(albums, text).map(({ name }) => name);
  expect(names("")).toHaveLength(3);
  expect(names(" hall  URL")).toEqual(["Urlaub Hallstatt"]);
  expect(names("2027")).toEqual(["Urlaub Hallstatt", "Zoo"]);
  expect(names("zoo 2026")).toEqual([]);
});

test("albums without a date have a group of their own", () => {
  const groups = byYear(albums).map(([year, list]) => [year, list.length]);
  expect(groups).toEqual([["2027", 2], ["", 1]]);
});
