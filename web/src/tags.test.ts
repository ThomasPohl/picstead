import { expect, test } from "vitest";
import { tagsOf } from "./tags";

test("several tags can be entered at once", () => {
  expect(tagsOf(" Garten,  Oma   Käthe ,, garten")).toEqual(["Garten", "Oma Käthe"]);
  expect(tagsOf(" , ")).toEqual([]);
  expect(tagsOf("x".repeat(60))).toEqual(["x".repeat(50)]);
});
