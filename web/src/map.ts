/** Geometry of the world map. The world is a square from 0 to 1 in both directions. */

import type { Size } from "./zoom";

export interface Point {
  x: number;
  y: number;
}

/** The point in the middle of the screen, and how many pixels wide the world is */
export interface View extends Point {
  scale: number;
}

/** The map data is not more precise than this. */
export const MAX_SCALE = 256 * 2 ** 9;
/** Mercator grows without limit towards the poles. */
const MAX_LATITUDE = 84;

export function project(longitude: number, latitude: number): Point {
  const limited = Math.min(MAX_LATITUDE, Math.max(-MAX_LATITUDE, latitude));
  const angle = (limited * Math.PI) / 180;
  const y = (1 - Math.log(Math.tan(angle) + 1 / Math.cos(angle)) / Math.PI) / 2;
  return { x: (longitude + 180) / 360, y };
}

/** The zoom level as common maps count it */
export function levelOf({ scale }: View): number {
  return Math.log2(scale / 256);
}

/** Keeps the scale within its limits and the world on the screen. */
export function clampView({ x, y, scale }: View, screen: Size): View {
  const limited = Math.min(MAX_SCALE, Math.max(screen.width, screen.height * 0.7, scale));
  const inside = (value: number, length: number) => {
    const half = length / 2 / limited;
    return half >= 0.5 ? 0.5 : Math.min(1 - half, Math.max(half, value));
  };
  return { x: inside(x, screen.width), y: inside(y, screen.height), scale: limited };
}

/** `at` is relative to the middle of the screen and keeps showing the same spot. */
export function zoomView(view: View, factor: number, at: Point, screen: Size): View {
  const { scale } = clampView({ ...view, scale: view.scale * factor }, screen);
  const moved = 1 / view.scale - 1 / scale;
  return clampView({ x: view.x + at.x * moved, y: view.y + at.y * moved, scale }, screen);
}

/** A view that shows all points with some space around them */
export function viewOf(points: Point[], screen: Size): View {
  if (!points.length) return clampView({ x: 0.5, y: 0.4, scale: 0 }, screen);
  const [left, right] = range(points.map(({ x }) => x));
  const [top, bottom] = range(points.map(({ y }) => y));
  const space = 0.6;
  const scale = Math.min(
    (screen.width * space) / Math.max(right - left, 1e-9),
    (screen.height * space) / Math.max(bottom - top, 1e-9),
    MAX_SCALE / 8,
  );
  return clampView({ x: (left + right) / 2, y: (top + bottom) / 2, scale }, screen);
}

function range(values: number[]): [number, number] {
  return values.reduce(
    ([low, high], value) => [Math.min(low, value), Math.max(high, value)],
    [Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY],
  );
}

/** Photos taken close to each other */
export interface Spot extends Point {
  longitude: number;
  latitude: number;
  count: number;
  /** The newest one */
  photo: string;
}

export interface Cluster extends Point {
  count: number;
  photo: string;
  /** West, south, east and north of everything inside, in degrees */
  box: [number, number, number, number];
}

/** Joins spots that would overlap. The spot with the most photos gives place and picture. */
export function cluster(spots: Spot[], distance: number): Cluster[] {
  const found: Cluster[] = [];
  // Only neighboring cells can hold a cluster that is close enough.
  const cells = new Map<string, Cluster[]>();
  for (const spot of [...spots].sort((a, b) => b.count - a.count)) {
    const [column, row] = [Math.floor(spot.x / distance), Math.floor(spot.y / distance)];
    let nearest: Cluster | undefined;
    let least = distance;
    for (let x = column - 1; x <= column + 1; x++) {
      for (let y = row - 1; y <= row + 1; y++) {
        for (const other of cells.get(`${x}/${y}`) ?? []) {
          const apart = Math.hypot(other.x - spot.x, other.y - spot.y);
          if (apart < least) [nearest, least] = [other, apart];
        }
      }
    }
    if (nearest) {
      const [west, south, east, north] = nearest.box;
      nearest.count += spot.count;
      nearest.box = [
        Math.min(west, spot.longitude),
        Math.min(south, spot.latitude),
        Math.max(east, spot.longitude),
        Math.max(north, spot.latitude),
      ];
      continue;
    }
    const { x, y, count, photo, longitude, latitude } = spot;
    const box: Cluster["box"] = [longitude, latitude, longitude, latitude];
    const created = { x, y, count, photo, box };
    found.push(created);
    const key = `${column}/${row}`;
    const cell = cells.get(key);
    if (cell) cell.push(created);
    else cells.set(key, [created]);
  }
  return found;
}
