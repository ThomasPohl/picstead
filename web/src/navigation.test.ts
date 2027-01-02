import "./german";
import { expect, test } from "vitest";
import type { Overview } from "./api";
import { collections, sectionOf } from "./navigation";

test("every page belongs to a part of the navigation", () => {
  expect(["#", "", "#stack/1", "#collage/x"].map(sectionOf)).toEqual(Array(4).fill("photos"));
  const grouped = ["#collections", "#albums", "#people", "#people?name=Anna", "#yearbook", "#map", "#map?1,2,3", "#search?album=7", "#search?person=Anna"];
  expect(grouped.map(sectionOf)).toEqual(grouped.map(() => "collections"));
  expect(["#search", "#search?q=Favoriten"].map(sectionOf)).toEqual(["search", "search"]);
  const waiting = ["#tasks", "#cleanup", "#cleanup?trash", "#review?blurry", "#sorting"];
  expect(waiting.map(sectionOf)).toEqual(waiting.map(() => "tasks"));
  expect(["#account", "#admin"].map(sectionOf)).toEqual(["account", "account"]);
});

const area = { id: "a", name: "Gemeinsam", others: ["ben"], images: 1, videos: 0 };
const overview = { areas: [area], faces: false, meters: false, edits: true } as unknown as Overview;
const names = (values: Partial<Overview>) =>
  collections({ ...overview, ...values }).map(({ name }) => name);

test("collections follow what is switched on", () => {
  expect(names({})).toEqual(["Alben", "Karte", "Eigene Orte", "Favoriten", "Videos", "Jahresrückblick", "Kameras"]);
  expect(names({ faces: true, meters: true })).toEqual(
    expect.arrayContaining(["Personen", "Zähler"]),
  );
});

test("who only views photos does not assign cameras", () => {
  expect(names({ edits: false })).toEqual(["Alben", "Karte", "Eigene Orte", "Favoriten", "Videos", "Jahresrückblick"]);
});

test("only an area without others is private", () => {
  const own = { ...area, id: "b", name: "Privat Anna", others: [] };
  expect(names({ areas: [area, own] })).toContain("Privat Anna");
  expect(names({ areas: [area, own] })).not.toContain("Gemeinsam");
  expect(names({ areas: [own] })).not.toContain("Privat Anna");
});
