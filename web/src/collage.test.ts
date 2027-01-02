import "./german";
import { expect, test } from "vitest";
import { LAYOUT_COUNT, arrangeCells, collageAddress, crop, themeName, themeOf, themeSearch } from "./collage";

test("the theme survives in the address", () => {
  const theme = "person:Oma & Opa";
  expect(themeOf(collageAddress(theme))).toBe(theme);
  expect(themeOf("#search")).toBeNull();
});

test("names and searches", () => {
  expect(themeName({ theme: "month:2025-01" })).toBe("Januar 2025");
  expect(themeName({ theme: "person:Oma: Käthe" })).toBe("Oma: Käthe");
  const trip = { theme: "trip:1", first: "2027-07-01", last: "2027-07-09", kind: "stay" as const };
  expect(themeName({ ...trip, stops: [["Hallstatt", "Österreich"]] })).toBe("Hallstatt");
  expect(themeSearch(trip)).toMatchObject({ first: "2027-07-01", last: "2027-07-09" });
  expect(themeSearch({ theme: "favorites:2024" })?.q).toBe("Favoriten 2024");
});

test("every layout fills the square without gaps", () => {
  for (let layout = 0; layout < LAYOUT_COUNT; layout++) {
    const cells = arrangeCells(layout, [1, 1.5, 0.7, 1.3, 1, 0.8]);
    const filled = new Set<string>();
    for (const [x, y, width, height] of cells) {
      for (let column = x; column < x + width; column++) {
        for (let row = y; row < y + height; row++) filled.add(`${column}/${row}`);
      }
    }
    expect(cells.reduce((sum, [, , width, height]) => sum + width * height, 0)).toBe(9);
    expect(filled.size).toBe(9);
  }
});

test("wide pictures get wide frames", () => {
  const cells = arrangeCells(3, [0.7, 1.8, 0.7, 1.8, 0.7, 1.8]);
  expect([cells[0], cells[2], cells[4]].every((cell) => cell![3] === 2)).toBe(true);
});

test("crops to the shape of the frame", () => {
  expect(crop(400, 300, 1)).toEqual([50, 0, 300, 300]);
  expect(crop(300, 400, 1)).toEqual([0, 40, 300, 300]);
});
