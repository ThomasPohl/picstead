import { expect, test } from "vitest";
import {
  HEADER,
  anchorAt,
  anchorTop,
  createLayout,
  afterRemoval,
  exists,
  neighbor,
  scrollTo,
  visibleRanges,
} from "./layout";
import { yearMarks } from "./scrubber";
import { packsIn } from "./timeline";

const months: [string, number][] = [
  ["2027-08", 250],
  ["2027-03", 4],
  ["2026-12", 7],
];
const layout = createLayout(months, 3, 304); // cells of 100 plus a gap of 2

test("sections follow each other and count within their year", () => {
  expect(layout.row).toBe(102);
  expect(layout.sections.map((section) => section.offset)).toEqual([0, 250, 0]);
  expect(layout.sections[1]?.top).toBe(layout.sections[0]?.height);
});

test("only visible rows are drawn", () => {
  const [range, ...others] = visibleRanges(layout, HEADER + 102 * 10, HEADER + 102 * 12);
  expect(others).toEqual([]);
  expect([range?.first, range?.end]).toEqual([30, 36]);
});

test("the last row ends with the last photo", () => {
  const ranges = visibleRanges(layout, layout.height - 200, layout.height);
  expect(ranges.at(-1)?.end).toBe(7);
});

test("every photo is covered while scrolling through", () => {
  const seen = new Set<string>();
  for (let top = 0; top < layout.height; top += 300) {
    for (const { section, first, end } of visibleRanges(layout, top, top + 300)) {
      for (let index = first; index < end; index++) seen.add(`${section.month} ${index}`);
    }
  }
  expect(seen.size).toBe(261);
});

test("a photo keeps its place when the grid changes", () => {
  const y = HEADER + 102 * 40 + 51;
  const anchor = anchorAt(layout, y);
  expect(anchor).toMatchObject({ month: "2027-08", photo: 120, rest: 0.5 });
  const wide = createLayout(months, 5, 304);
  const back = anchor && anchorAt(wide, anchorTop(wide, anchor));
  expect(back?.photo).toBe(120);
  expect(anchor && anchorTop(layout, anchor)).toBeCloseTo(y);
});

test("an empty timeline is harmless", () => {
  const empty = createLayout([], 3, 304);
  expect(visibleRanges(empty, 0, 1000)).toEqual([]);
  expect(anchorAt(empty, 0)).toBeNull();
});

test("packs are found across their borders", () => {
  const top = HEADER + 102 * 32;
  expect(packsIn(visibleRanges(layout, top, top + 300))).toEqual([
    { month: "2027-08", number: 0 },
    { month: "2027-08", number: 1 },
  ]);
});

test("each year is marked once", () => {
  expect(yearMarks(layout, layout.height, 500).map(({ year }) => year)).toEqual(["2027", "2026"]);
});

test("goes on with the next photo after a removal", () => {
  expect(afterRemoval(layout, { month: "2027-08", index: 3 })).toEqual({ month: "2027-08", index: 3 });
  expect(afterRemoval(layout, { month: "2027-08", index: 249 })).toEqual({ month: "2027-03", index: 0 });
  expect(afterRemoval(layout, { month: "2026-12", index: 6 })).toEqual({ month: "2026-12", index: 5 });
  expect(exists(layout, { month: "2027-03", index: 3 })).toBe(true);
  expect(exists(layout, { month: "2027-03", index: 4 })).toBe(false);
});

test("neighbors continue in the next month and end at the edges", () => {
  expect(neighbor(layout, { month: "2027-08", index: 249 }, 1)).toEqual({
    month: "2027-03",
    index: 0,
  });
  expect(neighbor(layout, { month: "2027-03", index: 0 }, -1)?.index).toBe(249);
  expect(neighbor(layout, { month: "2027-08", index: 0 }, -1)).toBeNull();
  expect(neighbor(layout, { month: "2026-12", index: 6 }, 1)).toBeNull();
});

test("the timeline only scrolls if the photo is hidden", () => {
  const photo = { month: "2027-08", index: 120 };
  const row = HEADER + 102 * 40;
  expect(scrollTo(layout, photo, row - 200, 600)).toBeNull();
  expect(scrollTo(layout, photo, 0, 600)).toBe(row - 249);
});
