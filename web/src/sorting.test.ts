import "./german";
import { expect, test } from "vitest";
import { ApiError, type SortRequest } from "./api";
import { requestText, sortProblem } from "./sorting";

const request: SortRequest = {
  id: "a", at: "2027-01-02T10:00:00+00:00", user: "anna", area: "test", to: "test", action: "sort", files: 12,
  finished: null, blocked: null, moved: 0, problems: {}, canUndo: false,
};

test("says what became of a request", () => {
  expect(requestText(request)).toHaveLength(1);
  expect(requestText(request)[0]).toMatch("12 Dateien warten auf den nächsten Lauf.");
  expect(requestText({ ...request, blocked: "read-only" })[1]).toMatch("nicht schreiben");
  const done = { ...request, finished: request.at, moved: 10, problems: { taken: 1, changed: 1 } };
  expect(requestText(done)[0]).toMatch("10 Dateien verschoben.");
  expect(requestText(done)[1]).toBe("1 Datei blieb liegen, weil am Ziel schon eine Datei mit diesem Namen liegt.");
});

test("explains why a request was refused", () => {
  expect(sortProblem(new ApiError(409, 0, "outdated"))).toMatch("Vorschau");
  expect(sortProblem(new ApiError(500))).toMatch("nicht geklappt");
});
