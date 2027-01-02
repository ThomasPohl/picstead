/** Themes and layouts of collages. The drawing itself is in collage-page.tsx. */

import type { Criteria, Theme } from "./api";
import { monthName } from "./format";
import { contentName } from "./names";
import { EMPTY } from "./search";
import { tripName } from "./trip-names";
import { t } from "./i18n";

const PAGE = "#collage?theme=";

export function collageAddress(theme: string): string {
  return PAGE + encodeURIComponent(theme);
}

/** The theme in an address, or null if it belongs to another page */
export function themeOf(hash: string): string | null {
  return hash.startsWith(PAGE) ? decodeURIComponent(hash.slice(PAGE.length)) : null;
}

function parts(theme: string): [kind: string, value: string] {
  const end = theme.indexOf(":");
  return [theme.slice(0, end), theme.slice(end + 1)];
}

export function themeName({ theme, kind, stops }: Theme): string {
  const [type, value] = parts(theme);
  if (type === "trip") return kind && stops ? tripName({ kind, stops }) : t("A trip");
  if (type === "month") return monthName(value);
  if (type === "favorites") return t("Favorites {value}", { value });
  return type === "word" ? contentName(value) : value;
}

/** The search that shows all photos of a theme, or null if there is none */
export function themeSearch({ theme, first, last }: Theme): Criteria | null {
  const [type, value] = parts(theme);
  if (type === "person") return { ...EMPTY, person: value };
  if (type === "trip") return first && last ? { ...EMPTY, first, last } : null;
  if (type === "month") return { ...EMPTY, q: monthName(value) };
  if (type === "favorites") return { ...EMPTY, q: t("Favorites {value}", { value }) };
  return { ...EMPTY, q: type === "word" ? contentName(value) : value };
}

/** Left, top, width and height in cells of a square with three rows and columns */
export type Cell = readonly [number, number, number, number];

const LAYOUTS: readonly (readonly Cell[])[] = [
  [[0, 0, 2, 2], [2, 0, 1, 1], [2, 1, 1, 1], [0, 2, 1, 1], [1, 2, 1, 1], [2, 2, 1, 1]],
  [[0, 0, 2, 1], [2, 0, 1, 1], [0, 1, 1, 1], [1, 1, 2, 1], [0, 2, 2, 1], [2, 2, 1, 1]],
  [[0, 0, 1, 1], [1, 0, 1, 1], [2, 0, 1, 1], [0, 1, 1, 1], [0, 2, 1, 1], [1, 1, 2, 2]],
  [[0, 0, 1, 2], [1, 0, 1, 1], [2, 0, 1, 2], [1, 1, 1, 2], [0, 2, 1, 1], [2, 2, 1, 1]],
];
export const LAYOUT_COUNT = LAYOUTS.length;

/**
 * A cell for each picture, in the order of the pictures. Wide pictures get wide cells as far
 * as possible, so that little is cut off.
 */
export function arrangeCells(layout: number, ratios: number[]): Cell[] {
  const cells = [...(LAYOUTS[layout % LAYOUTS.length] ?? [])].slice(0, ratios.length);
  const shape = ([, , width, height]: Cell) => width / height;
  const byShape = [...cells].sort((a, b) => shape(a) - shape(b));
  const order = ratios.map((ratio, index) => ({ ratio, index })).sort((a, b) => a.ratio - b.ratio);
  const found = new Array<Cell>(cells.length);
  order.forEach(({ index }, rank) => {
    const cell = byShape[rank];
    if (cell) found[index] = cell;
  });
  return found;
}

/** The part of a picture that fills a frame, a little above the middle, where faces are */
export function crop(width: number, height: number, ratio: number): [x: number, y: number, width: number, height: number] {
  if (width / height > ratio) {
    const part = height * ratio;
    return [(width - part) / 2, 0, part, height];
  }
  const part = width / ratio;
  return [0, (height - part) * 0.4, width, part];
}
