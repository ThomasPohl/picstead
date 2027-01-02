import "./german";
import { expect, test } from "vitest";
import type { MeterSeries, Photo } from "./api";
import { amount, editable, parseAmount, rate, seriesName, table, uses } from "./meters";

function series(...readings: [taken: string, value: string, fits?: boolean][]): MeterSeries {
  return {
    kind: "gas",
    meter: "7654321",
    register: null,
    readings: readings.map(([taken, value, fits = true], index) => ({
      photo: [`p${index}`, taken, "#fff", 0, 4, 3, null, null, 0, 0, 0] as Photo,
      kind: "gas",
      value,
      register: null,
      meter: "7654321",
      sure: true,
      hand: false,
      fits,
    })),
  };
}

test("understands numbers as people type them", () => {
  expect(parseAmount("24315,627")).toBe("24315.627");
  expect(parseAmount("24.315,8")).toBe("24315.8");
  expect(parseAmount("24.315")).toBe("24315");
  expect(parseAmount("007052")).toBe("7052");
  expect(parseAmount("12.5")).toBe("12.5");
  expect(parseAmount(" 7 052 ")).toBe("7052");
  expect(parseAmount("0")).toBe("0");
  for (const text of ["", "abc", "1,2,3", "-5", "1,2345", "1234567890"]) {
    expect(parseAmount(text)).toBeNull();
  }
  expect(parseAmount(editable("24315.80"))).toBe("24315.80");
});

test("shows numbers with their unit", () => {
  expect(amount("24315.80", "gas")).toBe("24.315,80 m³");
  expect(amount("7052", "power")).toBe("7.052 kWh");
  expect(rate(0.123, "gas")).toBe("0,12 m³");
  expect(rate(12.345, "power")).toBe("12,3 kWh");
  expect(seriesName({ kind: "power", register: "2.8.0" })).toBe("Strom, Einspeisung");
  expect(seriesName({ kind: "water", register: null })).toBe("Wasser");
});

test("knows the use between readings", () => {
  const found = uses(
    series(
      ["2025-01-01", "100"],
      ["2025-01-03", "999", false],
      ["2025-01-11", "120"],
      ["2025-01-11T13:00:00", "120.5"],
      ["2025-02", "130"],
      ["2025-01-21", "150"],
    ),
  );
  expect(found.map((use) => [use.amount, Math.round(use.perDay), use.index])).toEqual([
    [20, 2, 2],
    [30, 3, 5],
  ]);
  expect(uses(series(["2025-01-01", "100"]))).toEqual([]);
});

test("writes a table", () => {
  const lines = table([series(["2025-01-01T08:00:00", "100.5"], ["2025-01-02", "9", false])]).split("\r\n");
  expect(lines[1]).toBe("2025-01-01 08:00:00;Gas;;7654321;100,5;m³;");
  expect(lines[2]).toContain("bitte prüfen");
});
