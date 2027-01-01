import { expect, test } from "vitest";
import { problemText, progressText } from "./admin";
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
