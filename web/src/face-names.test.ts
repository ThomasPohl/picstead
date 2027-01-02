import { expect, test } from "vitest";
import type { Box } from "./api";
import { turnBox } from "./face-names";

test("finds faces in turned photos", () => {
  // In the corner at the top left, wider than high
  const box: Box = [0, 10, 30, 20];
  expect(turnBox(box, 0)).toEqual(box);
  // The left edge is at the top now.
  expect(turnBox(box, 90)).toEqual([70, 0, 20, 30]);
  expect(turnBox(box, 180)).toEqual([70, 70, 30, 20]);
  expect(turnBox(box, 270)).toEqual([10, 70, 20, 30]);
  expect(turnBox(turnBox(box, 90), 270)).toEqual(box);
});
