import "./german";
import { expect, test } from "vitest";
import type { DateConflict } from "./api";
import { datesText, ruleText, rulesFor, settledBy } from "./date-conflicts";

const conflict: DateConflict = {
  area: "a",
  folder: "20200814_Garten",
  camera: null,
  source: "exif",
  against: ["filename", "folder"],
  choices: [],
  photos: [],
  covers: [],
};

test("a rule repeats the decision for other photos", () => {
  expect(rulesFor(conflict, "folder")).toEqual([{ area: "a", prefer: "folder", over: "exif" }]);
  // Keeping what counts anyway has to settle every contradiction.
  expect(rulesFor(conflict, "exif").map(ruleText)).toEqual(["Kamera vor Dateiname", "Kamera vor Ordnername"]);
  // This source agrees with the camera, so there is nothing that a rule could compare.
  expect(rulesFor({ ...conflict, against: ["folder"] }, "filename")).toEqual([]);
});

test("how many photos a rule settles", () => {
  const groups: DateConflict[] = [
    { ...conflict, photos: ["1", "2"] },
    { ...conflict, against: ["folder"], photos: ["3"] },
    { ...conflict, area: "b", photos: ["4"] },
    { ...conflict, source: "filename", against: ["folder"], photos: ["5"] },
  ];
  const [first, second] = groups as [DateConflict, DateConflict];
  expect(settledBy(groups, first, "folder")).toBe(3);
  expect(settledBy(groups, first, "filename")).toBe(2);
  expect(settledBy(groups, first, "exif")).toBe(3);
  expect(settledBy(groups, second, "exif")).toBe(1);
});

test("the dates of a source", () => {
  expect(datesText({ first: "2004-01-01T00:00:00", last: "2004-01-01T10:00:00" })).toBe("1. Januar 2004");
  expect(datesText({ first: "2020-08", last: "2020-08" })).toBe("August 2020");
  expect(datesText({ first: "2004-01-01", last: "2004-01-02" })).toBe("1. Januar 2004 bis 2. Januar 2004");
});
