import { expect, test } from "vitest";
import type { Photo } from "./api";
import { Pdf, jpegSize } from "./pdf";
import { arrange, chosenIn, pagesOf } from "./yearbook";

const SPACE = { x: 10, y: 10, width: 270, height: 180 };

test("pages are filled evenly", () => {
  expect(pagesOf([1, 2, 3, 4, 5]).map((page) => page.length)).toEqual([3, 2]);
  expect(pagesOf([1, 2, 3, 4]).length).toBe(1);
  expect(pagesOf([])).toEqual([]);
});

test.each([[[1.5]], [[0.67]], [[1.5, 0.67]], [[1.5, 1.5, 1.5]], [[3, 0.3, 1.5, 1]]])("photos %j keep their shape and do not overlap", (aspects) => {
  const frames = arrange(aspects, SPACE);
  expect(frames.length).toBe(aspects.length);
  frames.forEach((frame, index) => {
    expect(frame.width / frame.height).toBeCloseTo(aspects[index] ?? 0);
    expect(frame.x).toBeGreaterThanOrEqual(SPACE.x - 0.01);
    expect(frame.y).toBeGreaterThanOrEqual(SPACE.y - 0.01);
    expect(frame.x + frame.width).toBeLessThanOrEqual(SPACE.x + SPACE.width + 0.01);
    expect(frame.y + frame.height).toBeLessThanOrEqual(SPACE.y + SPACE.height + 0.01);
    for (const other of frames.slice(index + 1)) {
      const beside = frame.x + frame.width <= other.x + 0.01;
      expect(beside || frame.y + frame.height <= other.y + 0.01).toBe(true);
    }
  });
});

test("changes apply to the suggestion", () => {
  const photo = (id: string) => [id] as unknown as Photo;
  const chapter = { month: "2027-01", photos: ["a", "b", "c"].map(photo), chosen: ["a", "b"] };
  expect(chosenIn(chapter, { photos: { a: false, c: true } }).map(([id]) => id)).toEqual(["b", "c"]);
});

// Only the header, which is all that matters here: 3 x 2 pixels in color
const JPEG = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 4, 0, 0, 0xff, 0xc0, 0, 17, 8, 0, 2, 0, 3, 3, 0, 0, 0]);

test("a PDF knows where its parts are", async () => {
  expect(jpegSize(JPEG)).toEqual({ width: 3, height: 2, colors: 3 });
  expect(() => jpegSize(new Uint8Array(20))).toThrow();
  const pdf = new Pdf(210, 210);
  pdf.image(JPEG, SPACE, 90);
  pdf.endPage();
  const bytes = new Uint8Array(await pdf.finish("Jahr ✓").arrayBuffer());
  const text = Array.from(bytes, (byte) => String.fromCharCode(byte)).join("");
  const start = Number(/startxref\n(\d+)/.exec(text)?.[1]);
  expect(text.slice(start, start + 4)).toBe("xref");
  const offsets = [...text.slice(start).matchAll(/^(\d{10}) 00000 n/gm)].map(([, offset]) => Number(offset));
  offsets.forEach((offset, index) => {
    expect(text.slice(offset, offset + 8)).toMatch(new RegExp(`^${index + 1} 0 obj`));
  });
  expect(offsets.length).toBe(6);
});
