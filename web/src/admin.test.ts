import "./german";
import { expect, test } from "vitest";
import { problemText, progressText, restoreText } from "./admin";
import { ApiError } from "./api";

test("explains why a change was refused", () => {
  expect(problemText(new ApiError(409, 0, "overlap"))).toMatch("überschneidet");
  expect(problemText(new ApiError(500))).toMatch("nicht geklappt");
  expect(problemText(new ApiError(429, 20, "Too many attempts"))).toMatch("20 Sekunden");
});

test("describes the step of a run", () => {
  expect(progressText({ step: "read", area: "Gemeinsam", done: 1200, total: 5000 })).toBe(
    "Lauf aktiv. Liest Dateien ein in Gemeinsam: 1.200 von 5.000",
  );
  expect(progressText({})).toBe("Lauf aktiv. Bereitet sich vor");
});

test("says what a trial with the backup has shown", () => {
  const test = { at: "2027-08-14T10:00:00+00:00", passed: true, files: 240, bytes: 1e9, same: 240, different: 0, unreadable: 0, unknown: 0, missing: 0, areas: ["Gemeinsam"] };
  const good = restoreText(test);
  expect(good).toHaveLength(1);
  expect(good[0]).toMatch("bestanden: 240 Dateien aus Gemeinsam stimmen mit dem Bestand überein.");
  const bad = restoreText({ ...test, passed: false, different: 1, missing: 3, unknown: 2 });
  expect(bad[0]).toMatch("nicht bestanden");
  expect(bad.slice(1)).toEqual([
    "1 Datei hat einen anderen Inhalt.",
    "3 Dateien aus denselben Ordnern fehlen in der Rücksicherung.",
    "2 Dateien sind Picstead unbekannt.",
  ]);
});
