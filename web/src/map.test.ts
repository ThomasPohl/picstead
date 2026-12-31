import { expect, test } from "vitest";
import { type Spot, clampView, cluster, project, viewOf, zoomView } from "./map";

const SCREEN = { width: 400, height: 700 };

function spot(longitude: number, latitude: number, count = 1): Spot {
  const photo = `${longitude}/${latitude}`;
  return { ...project(longitude, latitude), longitude, latitude, count, photo };
}

test("places lie where other maps show them", () => {
  expect(project(0, 0)).toEqual({ x: 0.5, y: 0.5 });
  const { x, y } = project(10, 53.55);
  expect(x).toBeCloseTo(0.5278, 4);
  expect(y).toBeCloseTo(0.3233, 3);
  expect(project(0, 90).y).toBeGreaterThan(0);
});

test("zooming keeps the spot below the finger", () => {
  const view = clampView({ x: 0.5, y: 0.4, scale: 4000 }, SCREEN);
  const at = { x: 120, y: -80 };
  const below = (v: typeof view) => [v.x + at.x / v.scale, v.y + at.y / v.scale];
  const closer = zoomView(view, 2, at, SCREEN);
  expect(closer.scale).toBe(8000);
  below(closer).forEach((value, index) => expect(value).toBeCloseTo(below(view)[index] ?? 0, 9));
});

test("the world cannot leave the screen", () => {
  const { x, y, scale } = clampView({ x: -3, y: 9, scale: 1 }, SCREEN);
  expect(scale).toBeGreaterThanOrEqual(SCREEN.width);
  expect(x).toBeCloseTo(SCREEN.width / 2 / scale);
  expect(y).toBe(0.5);
});

test("the first view shows all photos", () => {
  const spots = [spot(-74, 40.7), spot(10, 53.5), spot(18, -34)];
  const view = viewOf(spots, SCREEN);
  for (const { x, y } of spots) {
    expect(Math.abs(x - view.x) * view.scale).toBeLessThan(SCREEN.width / 2);
    expect(Math.abs(y - view.y) * view.scale).toBeLessThan(SCREEN.height / 2);
  }
  expect(viewOf([], SCREEN).scale).toBeGreaterThan(0);
});

test("close spots join and keep the largest one on top", () => {
  const spots = [spot(10, 53), spot(10.1, 53.1, 5), spot(-74, 40)];
  const [first, second, ...rest] = cluster(spots, 0.01);
  expect(rest).toEqual([]);
  expect(first).toMatchObject({ count: 6, photo: "10.1/53.1", box: [10, 53, 10.1, 53.1] });
  expect(second?.count).toBe(1);
  expect(cluster(spots, 0.00001)).toHaveLength(3);
});
