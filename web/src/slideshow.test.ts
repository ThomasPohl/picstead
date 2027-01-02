import { expect, test } from "vitest";
import { createLayout } from "./layout";
import { placeOf, positionAt, readSettings, sequence } from "./slideshow";

const layout = createLayout([["2027-08", 2], ["2026-12", 1], ["0000-00", 2]], 3, 304);

test("every order has each photo once", () => {
  expect([...sequence(layout, "newest")]).toEqual([0, 1, 2, 3, 4]);
  // From the oldest one, and those without a date at the end
  expect([...sequence(layout, "oldest")]).toEqual([2, 1, 0, 3, 4]);
  const mixed = [...sequence(layout, "random", () => 0)];
  expect(mixed).not.toEqual([0, 1, 2, 3, 4]);
  expect(mixed.sort()).toEqual([0, 1, 2, 3, 4]);
});

test("numbers and positions fit together", () => {
  for (let place = 0; place < 5; place++) {
    const position = positionAt(layout, place);
    expect(position && placeOf(layout, position)).toBe(place);
  }
  expect(positionAt(layout, 2)).toEqual({ month: "2026-12", index: 0 });
  expect(positionAt(layout, 5)).toBeNull();
});

test("damaged settings do not matter", () => {
  const defaults = { order: "oldest", seconds: 5, sound: false };
  expect(readSettings(null)).toEqual(defaults);
  expect(readSettings({ seconds: 0.001, order: "x" as "random" })).toEqual(defaults);
  expect(readSettings({ seconds: 20, order: "random", sound: true })).toEqual({ order: "random", seconds: 20, sound: true });
});
