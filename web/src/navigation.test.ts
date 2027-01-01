import { expect, test } from "vitest";
import type { Overview } from "./api";
import { collections, sectionOf } from "./navigation";

test("every page belongs to a part of the navigation", () => {
  expect(["#", "", "#stapel/1", "#collage/x"].map(sectionOf)).toEqual(Array(4).fill("photos"));
  const grouped = ["#sammlungen", "#alben", "#personen", "#karte", "#karte?1,2,3", "#suche?album=7", "#suche?person=Anna"];
  expect(grouped.map(sectionOf)).toEqual(grouped.map(() => "collections"));
  expect(["#suche", "#suche?q=Favoriten"].map(sectionOf)).toEqual(["search", "search"]);
  const waiting = ["#aufgaben", "#aufraeumen", "#aufraeumen?papierkorb", "#durchsehen?blurry", "#einsortieren"];
  expect(waiting.map(sectionOf)).toEqual(waiting.map(() => "tasks"));
  expect(["#konto", "#verwaltung"].map(sectionOf)).toEqual(["account", "account"]);
});

const area = { id: "a", name: "Gemeinsam", others: ["ben"], images: 1, videos: 0 };
const overview = { areas: [area], faces: false, meters: false } as unknown as Overview;
const names = (values: Partial<Overview>) =>
  collections({ ...overview, ...values }).map(({ name }) => name);

test("collections follow what is switched on", () => {
  expect(names({})).toEqual(["Alben", "Karte", "Favoriten", "Videos", "Kameras"]);
  expect(names({ faces: true, meters: true })).toEqual(
    expect.arrayContaining(["Personen", "Zähler"]),
  );
});

test("only an area without others is private", () => {
  const own = { ...area, id: "b", name: "Privat Anna", others: [] };
  expect(names({ areas: [area, own] })).toContain("Privat Anna");
  expect(names({ areas: [area, own] })).not.toContain("Gemeinsam");
  expect(names({ areas: [own] })).not.toContain("Privat Anna");
});
