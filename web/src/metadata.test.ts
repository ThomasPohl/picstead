import "./german";
import { expect, test } from "vitest";
import { cameraSettings, metadataName, metadataValue, sections } from "./metadata";

test("camera settings in one line", () => {
  expect(
    cameraSettings([
      ["EXIF", "FNumber", "1.78"],
      ["EXIF", "ExposureTime", "0.004"],
      ["EXIF", "ISOSpeedRatings", "100"],
      ["EXIF", "FocalLength", "6.86"],
      ["EXIF", "FocalLengthIn35mmFilm", "26"],
    ]),
  ).toBe("f/1,8 · 1/250 s · ISO 100 · 26 mm");
  expect(cameraSettings([["XMP", "FNumber", "2"]])).toBe("");
  expect(cameraSettings(null)).toBe("");
});

test("values stay readable", () => {
  expect(metadataValue("ExposureTime", "2.5")).toBe("2,5 s");
  expect(metadataValue("Flash", "16")).toBe("Nicht ausgelöst");
  expect(metadataValue("Flash", "25")).toBe("Ausgelöst");
  expect(metadataValue("Software", "17.5")).toBe("17.5");
  expect(metadataName("com.apple.quicktime.model")).toBe("model");
});

test("entries are grouped", () => {
  const grouped = sections([["EXIF", "a", "1"], ["GPS", "b", "2"], ["EXIF", "c", "3"]]);
  expect(grouped.map(([name, entries]) => [name, entries.length])).toEqual([["EXIF", 2], ["GPS", 1]]);
});
