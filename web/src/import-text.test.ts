import "./german";
import { expect, test } from "vitest";
import type { ImportExport, ImportRequest } from "./api";
import { importText, resultLines, unknownText, wanted } from "./import-text";

const found = {
  results: {
    known: { files: 3, size: 3_000_000 },
    better: { files: 1, size: 1_000_000 },
    new: { files: 2, size: 2_000_000 },
  },
} as ImportExport;

test("formats that stay", () => {
  expect(unknownText({ ...found, unknown: {} })).toBe("");
  expect(unknownText({ ...found, unknown: { ".gif": 2, "?": 1 } })).toBe(
    "3 Dateien bleiben im Export, weil Picstead das Format nicht kennt: 2-mal .gif, 1-mal ohne Endung.",
  );
});

const request: ImportRequest = {
  id: "1",
  at: "2027-01-01T20:00:00+00:00",
  user: "anna",
  area: "test",
  export: "google",
  withdrawn: false,
  files: null,
  finished: null,
  blocked: null,
  copied: 0,
  problems: {},
};

test("what an export would add", () => {
  expect(wanted(found)).toEqual({ files: 3, size: 3_000_000 });
  expect(resultLines(found).map((line) => line.split(": ")[1])).toEqual([
    "neu",
    "größer als die vorhandene Fassung",
    "schon genauso vorhanden",
  ]);
});

test("what became of a request", () => {
  expect(importText(request)[0]).toContain("wartet auf den nächsten Lauf.");
  expect(importText({ ...request, files: 5, copied: 2 })[0]).toContain("2 von 5 Dateien übernommen");
  expect(importText({ ...request, files: 5, blocked: "full" })[1]).toContain("nicht genug Platz");
  const done = { ...request, files: 5, finished: request.at, copied: 3, problems: { changed: 1, damaged: 1 } };
  expect(importText(done)).toEqual([
    expect.stringContaining("3 Dateien übernommen."),
    "1 Datei ist nicht wie im Export angekommen. Bitte den Datenspeicher prüfen.",
    "1 Datei wurde nicht übernommen, weil sie sich inzwischen geändert haben.",
  ]);
  expect(importText({ ...done, copied: 0, problems: { outdated: 1 } })[0]).toContain("nicht ausgeführt");
});
