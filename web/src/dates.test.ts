import { expect, test } from "vitest";
import { dateOf, farApart, partsOf } from "./dates";
import { monthName, takenAt } from "./format";

test("dates survive the form", () => {
  for (const value of ["2005-00", "2005-08", "2004-02-29", "2005-08-14T15:30:00"]) {
    expect(dateOf(partsOf(value))).toBe(value);
  }
});

test("only real dates are accepted", () => {
  const parts = { year: "2005", month: "2", day: "29", time: "" };
  expect(dateOf(parts)).toBeNull();
  expect(dateOf({ ...parts, day: "28" })).toBe("2005-02-28");
  expect(dateOf({ ...parts, month: "" })).toBe("2005-00");
  for (const year of ["", "05", "1066", "3005", "abcd"]) expect(dateOf({ ...parts, year })).toBeNull();
  expect(dateOf(partsOf("0000-00"))).toBeNull();
});

test("a year alone has a name", () => {
  expect(monthName("2005-00")).toBe("2005, Monat unbekannt");
  expect(takenAt("2005-00")).toBe("2005");
  expect(takenAt("0000-00")).toBe("Ohne Datum");
});

test("only very different dates are far apart", () => {
  expect(farApart("2027-09-20T23:31:00", "2027-09-18")).toBe(false);
  expect(farApart("2027-09-30", "2027-09")).toBe(false);
  expect(farApart("2004-01-01T00:00:00", "2027-09-18")).toBe(true);
  expect(farApart("0000-00", "2027-09-18")).toBe(true);
});
