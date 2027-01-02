import "./german";
import { expect, test } from "vitest";
import { albumName, period, tripName } from "./trip-names";

const stop = (town: string, country = "Norwegen"): [string, string] => [town, country];

test("proposes a name", () => {
  expect(tripName({ kind: "stay", stops: [stop("Hallstatt", "Österreich")] })).toBe("Hallstatt");
  expect(tripName({ kind: "tour", stops: [stop("Bergen"), stop("Oslo"), stop("Bergen")] })).toBe(
    "Bergen und Oslo",
  );
  const ports = [stop("Kiel", "Deutschland"), stop("Bergen"), stop("Geiranger"), stop("Oslo")];
  expect(tripName({ kind: "cruise", stops: ports })).toBe("Kreuzfahrt Norwegen");
  expect(tripName({ kind: "tour", stops: ports.slice(1).concat([stop("Flåm")]) })).toBe(
    "Rundreise Norwegen",
  );
  const many = ["A", "B", "C", "D", "E"].map((name) => stop(name, `Land ${name}`));
  expect(tripName({ kind: "cruise", stops: many })).toBe("Kreuzfahrt A und B");
});

test("adds month and year to the name of an album", () => {
  const trip = { kind: "stay" as const, stops: [stop("Hallstatt", "Österreich")], first: "2027-07-28" };
  expect(albumName({ ...trip, last: "2027-07-31" })).toBe("Hallstatt, Juli 2027");
  expect(albumName({ ...trip, last: "2027-08-03" })).toMatch(/^Hallstatt, Juli ?– ?August 2027$/);
  expect(albumName({ ...trip, last: "2028-01-03" })).toBe("Hallstatt, Juli 2027 – Januar 2028");
});

test("shortens a period", () => {
  expect(period("2027-07-01", "2027-07-01")).toBe("1. Juli 2027");
  expect(period("2027-07-01", "2027-07-09")).toBe("1. bis 9. Juli 2027");
  expect(period("2027-07-28", "2027-08-03")).toBe("28. Juli bis 3. August 2027");
  expect(period("2027-12-28", "2028-01-03")).toBe("28. Dezember 2027 bis 3. Januar 2028");
});
