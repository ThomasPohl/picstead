import { expect, test } from "vitest";
import { positionOf } from "./position";

test("positions as map apps copy them", () => {
  const spot = { latitude: 47.5622, longitude: 13.6493 };
  for (const text of ["47.5622, 13.6493", " 47.5622,13.6493 ", "47,5622 13,6493", "47,5622; 13,6493", "(47.5622°, 13.6493°)"]) {
    expect(positionOf(text)).toEqual(spot);
  }
  expect(positionOf("-33.85, -151.2")).toEqual({ latitude: -33.85, longitude: -151.2 });
  for (const text of ["", "Hallstatt", "47, 13", "95.1, 13.2", "47.5, 181.5", "47.5"]) {
    expect(positionOf(text)).toBeNull();
  }
});
