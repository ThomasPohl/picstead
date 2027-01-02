import "./german";
import { expect, test } from "vitest";
import { groups, matching } from "./albums-page";
import type { Album } from "./api";

const album = (name: string, date: string | null): Album => ({
  id: name,
  name,
  area: "a",
  folder: name,
  date,
  photos: 1,
  cover: "x",
  own: false,
});
const albums = [album("Urlaub Hallstatt", "2027-08-02"), album("Zoo", "2027"), album("Alt", null)];

test("albums are found by name and date", () => {
  const names = (text: string) => matching(albums, text).map(({ name }) => name);
  expect(names("")).toHaveLength(3);
  expect(names(" hall  URL")).toEqual(["Urlaub Hallstatt"]);
  expect(names("2027")).toEqual(["Urlaub Hallstatt", "Zoo"]);
  expect(names("zoo 2026")).toEqual([]);
});

test("albums made by hand come first, those without a date last", () => {
  const own = { ...album("Beste", "2026-01-01"), own: true };
  const found = groups([...albums, own]).map(([title, list]) => [title, list.length]);
  expect(found).toEqual([["Eigene Alben", 1], ["2027", 2], ["Ohne Datum", 1]]);
});
