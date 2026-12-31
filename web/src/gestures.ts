/** Turns touches, mouse and trackpad into the actions of the full-screen view. */

import { FITTED, type Size, type Zoom, clamp, swipeStep, zoomAt } from "./zoom";

const START_DISTANCE = 8;
const DOUBLE_TAP = 280;
const DOUBLE_TAP_DISTANCE = 40;
const DOUBLE_TAP_SCALE = 2.5;
const CLOSE_DISTANCE = 110;
const CLOSE_SPEED = 0.5;
/** Resistance before the first and after the last photo */
const RESISTANCE = 0.3;

interface Point {
  x: number;
  y: number;
}

export interface Actions {
  screen: () => Size;
  /** Size of the current photo at scale 1 */
  frame: () => Size;
  canStep: (step: -1 | 1) => boolean;
  /** Draws the state. `animate` is set when a gesture has ended. */
  draw: (state: { zoom: Zoom; swipe: number; drop: number }, animate: boolean) => void;
  step: (step: -1 | 1) => void;
  tap: () => void;
  close: () => void;
}

type Mode = "idle" | "undecided" | "swipe" | "drop" | "pan" | "pinch" | "ignored";

export class Gestures {
  zoom: Zoom = FITTED;
  private mode: Mode = "idle";
  private readonly points = new Map<number, Point>();
  private start: Point = { x: 0, y: 0 };
  private startZoom: Zoom = FITTED;
  private startDistance = 1;
  private last = { x: 0, y: 0, time: 0 };
  private speed: Point = { x: 0, y: 0 };
  private lastTap = { x: 0, y: 0, time: Number.NEGATIVE_INFINITY };
  private tapTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly actions: Actions) {}

  /** Call when another photo is shown or the screen changes. */
  reset() {
    this.zoom = FITTED;
    this.mode = this.points.size ? "ignored" : "idle";
    this.draw(false);
  }

  stop() {
    clearTimeout(this.tapTimer);
  }

  down(id: number, point: Point, time: number) {
    this.points.set(id, point);
    if (this.points.size === 1) {
      this.begin("undecided", point);
      this.last = { ...point, time };
      this.speed = { x: 0, y: 0 };
    } else if (this.points.size === 2 && this.mode !== "ignored") {
      // Also ends a swipe that was started by the first finger.
      const [center, distance] = this.pair();
      this.begin("pinch", center);
      this.startDistance = Math.max(1, distance);
      this.draw(false);
    }
  }

  move(id: number, point: Point, time: number) {
    if (!this.points.has(id)) return;
    this.points.set(id, point);
    if (this.mode === "pinch") {
      const [center, distance] = this.pair();
      const scale = (this.startZoom.scale * distance) / this.startDistance;
      this.zoom = this.clamped(zoomAt(this.startZoom, scale, this.start, center));
      this.draw(false);
      return;
    }
    const moved = { x: point.x - this.start.x, y: point.y - this.start.y };
    if (this.mode === "undecided") {
      if (Math.hypot(moved.x, moved.y) < START_DISTANCE) return;
      if (this.zoom.scale > 1) this.mode = "pan";
      else if (Math.abs(moved.x) >= Math.abs(moved.y)) this.mode = "swipe";
      else this.mode = moved.y > 0 ? "drop" : "ignored";
    }
    const elapsed = time - this.last.time;
    if (elapsed > 0) {
      this.speed = { x: (point.x - this.last.x) / elapsed, y: (point.y - this.last.y) / elapsed };
      this.last = { ...point, time };
    }
    if (this.mode === "pan") {
      const { scale, x, y } = this.startZoom;
      this.zoom = this.clamped({ scale, x: x + moved.x, y: y + moved.y });
    }
    this.draw(false);
  }

  up(id: number, time: number, cancelled = false) {
    const point = this.points.get(id);
    if (!point) return;
    this.points.delete(id);
    const mode = this.mode;
    if (this.points.size > 0) {
      const [rest] = this.points.values();
      // After a pinch, the remaining finger moves the photo.
      if (mode === "pinch" && rest) this.begin(this.zoom.scale > 1 ? "pan" : "ignored", rest);
      return;
    }
    const { swipe, drop } = this.offsets(point);
    this.mode = "idle";
    // A finger that rested before lifting has no speed.
    const speed = time - this.last.time > 80 ? { x: 0, y: 0 } : this.speed;
    if (cancelled) {
      this.draw(true);
    } else if (mode === "undecided") {
      this.tapped(point, time);
    } else if (mode === "swipe") {
      const step = swipeStep(swipe, speed.x, this.actions.screen().width);
      if (step && this.actions.canStep(step)) this.actions.step(step);
      else this.draw(true);
    } else if (mode === "drop" && (drop > CLOSE_DISTANCE || (drop > 30 && speed.y > CLOSE_SPEED))) {
      this.actions.close();
    } else {
      this.draw(true);
    }
  }

  wheel(point: Point, delta: number) {
    if (this.points.size) return;
    this.zoomTo(this.zoom.scale * Math.exp(-delta * 0.004), point, false);
  }

  zoomTo(scale: number, point: Point = { x: 0, y: 0 }, animate = true) {
    this.zoom = scale < 1.02 ? FITTED : this.clamped(zoomAt(this.zoom, scale, point));
    this.draw(animate);
  }

  private tapped(point: Point, time: number) {
    const near = Math.hypot(point.x - this.lastTap.x, point.y - this.lastTap.y);
    if (time - this.lastTap.time < DOUBLE_TAP && near < DOUBLE_TAP_DISTANCE) {
      clearTimeout(this.tapTimer);
      this.lastTap.time = Number.NEGATIVE_INFINITY;
      this.zoomTo(this.zoom.scale > 1 ? 1 : DOUBLE_TAP_SCALE, point);
      return;
    }
    this.lastTap = { ...point, time };
    clearTimeout(this.tapTimer);
    this.tapTimer = setTimeout(this.actions.tap, DOUBLE_TAP);
  }

  private begin(mode: Mode, point: Point) {
    this.mode = mode;
    this.start = point;
    this.startZoom = this.zoom;
  }

  private pair(): [center: Point, distance: number] {
    const [one, two] = [...this.points.values()] as [Point, Point];
    return [
      { x: (one.x + two.x) / 2, y: (one.y + two.y) / 2 },
      Math.hypot(one.x - two.x, one.y - two.y),
    ];
  }

  private clamped(zoom: Zoom): Zoom {
    return clamp(zoom, this.actions.frame(), this.actions.screen());
  }

  private offsets(point: Point) {
    const swipe = this.mode === "swipe" ? point.x - this.start.x : 0;
    const free = swipe === 0 || this.actions.canStep(swipe < 0 ? 1 : -1);
    return {
      swipe: free ? swipe : swipe * RESISTANCE,
      drop: this.mode === "drop" ? Math.max(0, point.y - this.start.y) : 0,
    };
  }

  private draw(animate: boolean) {
    const [point] = this.points.values();
    const offsets = point ? this.offsets(point) : { swipe: 0, drop: 0 };
    this.actions.draw({ zoom: this.zoom, ...offsets }, animate);
  }
}
