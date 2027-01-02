import "./german";
import { expect, test } from "vitest";
import type { Photo } from "./api";
import { exifDate, exportName, fileName, uniqueNames, withDate } from "./export";

const photo = (taken: string, isVideo: 0 | 1 = 0): Photo => [
  "x", taken, "aabbcc", isVideo, 4, 3, null, null, 0, 0, 0,
];

test("names are as precise as the date", () => {
  expect(exportName(photo("2027-08-14T15:30:00"))).toBe("Foto 2027-08-14 15.30.00");
  expect(exportName(photo("2027-08-14", 1))).toBe("Video 2027-08-14");
  expect(exportName(photo("2027-00"))).toBe("Foto 2027");
  expect(exportName(photo("0000-00"))).toBe("Foto");
});

test("no name appears twice", () => {
  const files = ["a.jpg", "A.jpg", "a.jpg", "b"].map((name) => new File([], name));
  expect(uniqueNames(files).map(({ name }) => name)).toEqual(["a.jpg", "A (2).jpg", "a (3).jpg", "b"]);
});

test("the service names the original", () => {
  expect(fileName('attachment; filename="a b.jpg"')).toBe("a b.jpg");
  expect(fileName("attachment; filename*=utf-8''K%C3%A4the.jpg")).toBe("Käthe.jpg");
  expect(fileName("")).toBe("");
});

test("only a known day gets into the file", () => {
  expect(exifDate("2027-08-14T15:30:07.5")).toBe("2027:08:14 15:30:07");
  expect(exifDate("2027-08-14")).toBe("2027:08:14 12:00:00");
  for (const taken of ["2027-08", "2027-00", "0000-00"]) expect(exifDate(taken)).toBe(null);
  const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xd9]);
  expect(withDate(jpeg, null)).toBe(jpeg);
  const dated = withDate(jpeg, "2027:08:14 15:30:07");
  expect([...dated.subarray(0, 4)]).toEqual([0xff, 0xd8, 0xff, 0xe1]);
  expect(new DataView(dated.buffer).getUint16(4)).toBe(dated.length - 6);
  expect([...dated.subarray(-2)]).toEqual([0xff, 0xd9]);
});
