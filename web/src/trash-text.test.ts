import "./german";
import { expect, test } from "vitest";
import { ApiError, type TrashRequest } from "./api";
import { lastText, trashProblem, trashText } from "./trash-text";

const request: TrashRequest = {
  id: "1",
  at: "2027-01-02T10:00:00+00:00",
  user: "anna",
  area: "a",
  files: 3,
  finished: null,
  blocked: null,
  deleted: 0,
  problems: {},
};

test("what became of a request", () => {
  expect(trashText(request)[0]).toContain("3 Dateien warten auf den nächsten Lauf.");
  expect(trashText({ ...request, blocked: "locked", deleted: 1 })).toEqual([
    expect.stringContaining("2 Dateien warten"),
    "Die Konfiguration erlaubt das Löschen hier nicht mehr.",
  ]);
  expect(trashText({ ...request, finished: request.at, deleted: 2, problems: { withdrawn: 1 } })).toEqual([
    expect.stringContaining("2 Dateien gelöscht."),
    "1 Datei blieb liegen, weil jemand sie zurückgeholt hat.",
  ]);
});

test("what is lost", () => {
  expect(lastText(3, 0)).toContain("noch eine gleiche Datei");
  expect(lastText(3, 1)).toBe("1 Bild davon gibt es danach nirgends mehr in diesem Bereich.");
  expect(lastText(3, 3)).toBe("Danach gibt es sie in diesem Bereich nirgends mehr.");
});

test("why it is not possible", () => {
  expect(trashProblem(new ApiError(409, 0, "outdated"))).toContain("noch einmal");
});
