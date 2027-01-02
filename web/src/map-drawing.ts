/** Draws countries, lakes and names. The data comes from backend/tools/build_map.py. */

import { type Point, type View, levelOf, project } from "./map";
import type { Size } from "./zoom";
import { countryName, townName } from "./names";

/** Name, longitude, latitude and the zoom level from which on it is shown */
type Name = [name: string, longitude: number, latitude: number, level: number];

interface MapData {
  /** Rings of each country as steps in hundredths of a degree */
  lands: number[][][];
  lakes: number[][];
  countries: Name[];
  cities: Name[];
}

interface Shape {
  path: Path2D;
  left: number;
  top: number;
  right: number;
  bottom: number;
}

interface Label extends Point {
  name: string;
  level: number;
  isCity: boolean;
}

export interface World {
  lands: Shape[];
  lakes: Shape[];
  /** The most important ones first */
  labels: Label[];
}

const STEPS_PER_DEGREE = 100;
/** More would only cost time on phones. */
const MAX_PIXEL_RATIO = 2;
/** From this level on, the names of countries are in the way. */
const COUNTRIES_UNTIL = 6;
/** Names appear a little later than on large screens, because there is less space. */
const LATER = 0.4;

export function prepare({ lands, lakes, countries, cities }: MapData): World {
  const label = (isCity: boolean) => ([name, longitude, latitude, level]: Name) => ({
    ...project(longitude, latitude),
    name: isCity ? townName(name) : countryName(name),
    level: level + LATER,
    isCity,
  });
  return {
    lands: lands.flatMap((rings) => (rings.length ? [shapeOf(rings)] : [])),
    lakes: lakes.map((ring) => shapeOf([ring])),
    labels: [...countries.map(label(false)), ...cities.map(label(true))],
  };
}

function shapeOf(rings: number[][]): Shape {
  const path = new Path2D();
  const shape = { path, left: 1, top: 1, right: 0, bottom: 0 };
  for (const ring of rings) {
    let [longitude, latitude] = [0, 0];
    for (let index = 0; index < ring.length; index += 2) {
      longitude += ring[index] ?? 0;
      latitude += ring[index + 1] ?? 0;
      const { x, y } = project(longitude / STEPS_PER_DEGREE, latitude / STEPS_PER_DEGREE);
      if (index) path.lineTo(x, y);
      else path.moveTo(x, y);
      shape.left = Math.min(shape.left, x);
      shape.right = Math.max(shape.right, x);
      shape.top = Math.min(shape.top, y);
      shape.bottom = Math.max(shape.bottom, y);
    }
    path.closePath();
  }
  return shape;
}

export interface Marker {
  left: number;
  top: number;
  size: number;
}

export function drawWorld(
  canvas: HTMLCanvasElement,
  world: World,
  view: View,
  screen: Size,
  markers: Marker[],
) {
  const context = canvas.getContext("2d");
  if (!context) return;
  const ratio = Math.min(MAX_PIXEL_RATIO, window.devicePixelRatio);
  const [width, height] = [Math.round(screen.width * ratio), Math.round(screen.height * ratio)];
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  // Colors come from the style sheet, which knows light and dark. See `.world canvas`.
  const style = getComputedStyle(canvas);
  const [land, line, water] = [style.caretColor, style.outlineColor, style.backgroundColor];

  const scale = view.scale * ratio;
  const [left, top] = [width / 2 - view.x * scale, height / 2 - view.y * scale];
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.clearRect(0, 0, width, height);
  context.setTransform(scale, 0, 0, scale, left, top);
  context.lineWidth = ratio / scale;
  context.lineJoin = "round";
  context.strokeStyle = line;
  for (const [shapes, color] of [
    [world.lands, land],
    [world.lakes, water],
  ] as const) {
    context.fillStyle = color;
    for (const { path, ...box } of shapes) {
      const outside =
        box.right * scale + left < 0 ||
        box.left * scale + left > width ||
        box.bottom * scale + top < 0 ||
        box.top * scale + top > height;
      // Smaller than a pixel
      if (outside || (box.right - box.left) * scale < 1) continue;
      context.fill(path, "evenodd");
      context.stroke(path);
    }
  }

  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  drawLabels(context, world.labels, view, screen, markers, style.color, land);
}

function drawLabels(
  context: CanvasRenderingContext2D,
  labels: Label[],
  view: View,
  screen: Size,
  markers: Marker[],
  color: string,
  halo: string,
) {
  const level = levelOf(view);
  const taken = markers.map(({ left, top, size }) => ({
    left: left - size / 2,
    right: left + size / 2,
    top: top - size / 2,
    bottom: top + size / 2,
  }));
  context.fillStyle = color;
  context.strokeStyle = halo;
  context.lineWidth = 3;
  context.textBaseline = "middle";
  for (const { name, x, y, level: from, isCity } of labels) {
    if (level < from || (!isCity && level > COUNTRIES_UNTIL)) continue;
    const across = (x - view.x) * view.scale + screen.width / 2;
    const down = (y - view.y) * view.scale + screen.height / 2;
    if (across < 0 || down < 0 || across > screen.width || down > screen.height) continue;
    context.font = isCity ? "13px system-ui, sans-serif" : "600 14px system-ui, sans-serif";
    const length = context.measureText(name).width;
    // Cities have a dot with the name next to it.
    const start = isCity ? across + 7 : across - length / 2;
    const box = {
      left: isCity ? across - 4 : start,
      right: start + length + 4,
      top: down - 9,
      bottom: down + 9,
    };
    const covered = taken.some(
      (other) =>
        box.left < other.right &&
        box.right > other.left &&
        box.top < other.bottom &&
        box.bottom > other.top,
    );
    if (covered) continue;
    taken.push(box);
    context.strokeText(name, start, down);
    context.fillText(name, start, down);
    if (isCity) {
      context.beginPath();
      context.arc(across, down, 2.5, 0, 2 * Math.PI);
      context.fill();
    }
  }
}
