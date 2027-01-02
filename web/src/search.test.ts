import "./german";
import { afterEach, expect, test, vi } from "vitest";
import { type Criteria, type Photo, api } from "./api";
import { EMPTY, arrange, criteriaOf, searchAddress } from "./search";

const photo = (id: string, takenAt: string): Photo => [id, takenAt, "ffffff", 0, 4, 3, null, null, 0, 0, 0];
const signal = new AbortController().signal;

afterEach(() => vi.restoreAllMocks());

test("the search survives in the address", () => {
  const searches: Criteria[] = [
    EMPTY,
    { ...EMPTY, q: "Köln & 50% / #1?" },
    { q: "2027", area: "gemeinsam", camera: "Apple iPhone 16", media: "video", unknown: "conflict", box: "9.5,53,10.5,54", first: "2027-07-01", last: "2027-07-09", album: "0a", tag: "Oma & Opa", person: "Käthe", by: "Opa" },
  ];
  for (const criteria of searches) {
    expect(criteriaOf(searchAddress(criteria))).toEqual(criteria);
  }
  expect(criteriaOf("#account")).toBeNull();
  expect(criteriaOf("")).toBeNull();
  expect(criteriaOf("#search?q=%E0%A4%A&media=text")?.media).toBe("");
});

test("results are grouped like the library", async () => {
  const photos = [
    ...Array.from({ length: 150 }, (_, index) => photo(`a${index}`, "2027-08-03T12:00:00")),
    photo("b", "2027-01-02"),
    photo("c", "2025-12"),
  ];
  const { months, source } = arrange({ run: "7", photos });
  expect(months).toEqual([
    ["2027-08", 150],
    ["2027-01", 1],
    ["2025-12", 1],
  ]);
  const year = await source.year("2027", signal);
  expect(year.run).toBe("7");
  expect(year.photos).toHaveLength(151);
  expect(year.packs["2027-08"]).toHaveLength(2);
  expect(year.packs["2025-12"]).toBeUndefined();

  const tiles = vi.spyOn(api, "tiles").mockResolvedValue(new ArrayBuffer(0));
  await source.pack("2027-08", 1, "found", signal);
  expect(tiles.mock.calls[0]?.[0]).toBe("7");
  expect(tiles.mock.calls[0]?.[1]).toHaveLength(50);
  expect(tiles.mock.calls[0]?.[1][0]).toBe("a100");
});
