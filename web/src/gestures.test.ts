import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Gestures } from "./gestures";
import { clamp, fit, swipeStep, zoomAt } from "./zoom";

const screen = { width: 400, height: 800 };
const actions = {
  screen: () => screen,
  frame: () => ({ width: 400, height: 300 }),
  canStep: vi.fn((_step: -1 | 1) => true),
  draw: vi.fn(),
  step: vi.fn(),
  tap: vi.fn(),
  close: vi.fn(),
};
let gestures: Gestures;

beforeEach(() => {
  vi.useFakeTimers();
  gestures = new Gestures(actions);
});

afterEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
});

/** Moves one finger in ten steps. */
function drag(x: number, y: number, duration: number, from = { x: 0, y: 0 }) {
  gestures.down(1, from, 0);
  for (let step = 1; step <= 10; step++) {
    const point = { x: from.x + (x * step) / 10, y: from.y + (y * step) / 10 };
    gestures.move(1, point, (duration * step) / 10);
  }
  gestures.up(1, duration);
}

const lastDrawn = () => actions.draw.mock.lastCall?.[0];

test("a quick swipe changes the photo, a short slow one does not", () => {
  drag(-80, 5, 100);
  expect(actions.step).toHaveBeenLastCalledWith(1);
  drag(80, 5, 100);
  expect(actions.step).toHaveBeenLastCalledWith(-1);
  drag(-80, 5, 1000);
  expect(actions.step).toHaveBeenCalledTimes(2);
  expect(lastDrawn()).toMatchObject({ swipe: 0 });
});

test("the first and last photo resist", () => {
  actions.canStep.mockReturnValueOnce(false).mockReturnValue(false);
  drag(-300, 0, 100);
  expect(actions.step).not.toHaveBeenCalled();
  expect(actions.draw.mock.calls.at(-2)?.[0].swipe).toBeCloseTo(-90);
  actions.canStep.mockReturnValue(true);
});

test("pulling down closes, pulling up does nothing", () => {
  drag(5, -300, 200);
  expect(actions.close).not.toHaveBeenCalled();
  drag(5, 150, 1000);
  expect(actions.close).toHaveBeenCalledTimes(1);
});

test("one tap toggles the bars, two taps zoom in and out", () => {
  const tap = (time: number) => {
    gestures.down(1, { x: 50, y: 20 }, time);
    gestures.up(1, time + 20);
  };
  tap(0);
  vi.runAllTimers();
  expect(actions.tap).toHaveBeenCalledTimes(1);
  tap(1000);
  tap(1150);
  vi.runAllTimers();
  expect(gestures.zoom.scale).toBe(2.5);
  tap(2000);
  tap(2150);
  vi.runAllTimers();
  expect(gestures.zoom.scale).toBe(1);
  expect(actions.tap).toHaveBeenCalledTimes(1);
});

test("two fingers zoom, and the remaining finger moves the photo", () => {
  gestures.down(1, { x: -50, y: 0 }, 0);
  gestures.down(2, { x: 50, y: 0 }, 10);
  gestures.move(1, { x: -150, y: 0 }, 20);
  gestures.move(2, { x: 150, y: 0 }, 30);
  expect(gestures.zoom).toEqual({ scale: 3, x: 0, y: 0 });
  gestures.up(2, 40);
  gestures.move(1, { x: -100, y: 0 }, 50);
  gestures.up(1, 60);
  expect(gestures.zoom).toEqual({ scale: 3, x: 50, y: 0 });
  expect(actions.step).not.toHaveBeenCalled();
});

test("a zoomed photo is moved instead of swiped or closed", () => {
  gestures.zoomTo(3);
  drag(-100, 0, 100);
  drag(0, 200, 100);
  expect(actions.step).not.toHaveBeenCalled();
  expect(actions.close).not.toHaveBeenCalled();
  expect(gestures.zoom.x).toBe(-100);
});

test("a cancelled touch changes nothing", () => {
  gestures.down(1, { x: 0, y: 0 }, 0);
  gestures.move(1, { x: -300, y: 0 }, 50);
  gestures.up(1, 60, true);
  expect(actions.step).not.toHaveBeenCalled();
  expect(lastDrawn()).toMatchObject({ swipe: 0 });
});

test("photos fit on the screen in both directions", () => {
  expect(fit({ width: 4000, height: 3000 }, screen)).toEqual({ width: 400, height: 300 });
  expect(fit({ width: 1000, height: 4000 }, screen)).toEqual({ width: 200, height: 800 });
});

test("zooming keeps the spot below the finger", () => {
  const zoom = zoomAt({ scale: 1, x: 0, y: 0 }, 2, { x: 100, y: 50 });
  // The spot was at (100, 50) in the photo and is drawn at 2 * spot + offset.
  expect([2 * 100 + zoom.x, 2 * 50 + zoom.y]).toEqual([100, 50]);
});

test("edges stay outside of the screen", () => {
  const frame = { width: 400, height: 300 };
  expect(clamp({ scale: 2, x: 999, y: 999 }, frame, screen)).toEqual({ scale: 2, x: 200, y: 0 });
});

test("moving back before letting go stays at the photo", () => {
  expect(swipeStep(-100, 0.8, 400)).toBe(0);
  expect(swipeStep(-200, 0, 400)).toBe(1);
});
