import "./german";
import { expect, test } from "vitest";
import type { Cleanup } from "./api";
import { tasksIn } from "./tasks";

const nothing = {
  run: "1",
  duplicates: { total: 0, groups: [] },
  versions: { total: 0, groups: [] },
  trash: { total: 3, photos: [] },
  review: { screenshots: 0, blurry: 0 },
  dates: 0,
  imports: 0,
} as unknown as Cleanup;

test("the trash alone is no task", () => {
  expect(tasksIn(nothing)).toEqual([]);
});

test("duplicates and versions are one task with a few photos", () => {
  const groups = Array.from({ length: 6 }, (_, index) => [{ id: `p${index}` }, { id: "copy" }]);
  const found = { ...nothing, duplicates: { total: 1, groups }, versions: { total: 2, groups: [] } };
  const tasks = tasksIn(found as unknown as Cleanup);
  expect(tasks).toHaveLength(1);
  expect(tasks[0]?.detail).toBe("1 Bild mehrfach vorhanden, 2 Bilder in mehreren Fassungen");
  expect(tasks[0]?.photos).toEqual(["p0", "p1", "p2", "p3"]);
});

test("who may not delete has nothing to sort out", () => {
  const found = { ...nothing, duplicates: { total: 1, groups: [] }, review: { screenshots: 2, blurry: 1 }, dates: 1 };
  expect(tasksIn(found as unknown as Cleanup, false)).toHaveLength(1);
});

test("an export that somebody may confirm", () => {
  expect(tasksIn({ ...nothing, imports: 1 })[0]).toMatchObject({
    detail: "1 Export ist geprüft und enthält Neues",
    address: "#import",
  });
});

test("suggestions lead to their own pages", () => {
  const tasks = tasksIn({ ...nothing, review: { screenshots: 2, blurry: 1 } });
  expect(tasks.map(({ address }) => address)).toEqual(["#review?blurry", "#review?screenshots"]);
});
