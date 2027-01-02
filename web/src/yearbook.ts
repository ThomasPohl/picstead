/** What goes where in the review of a year. Pure functions, all lengths in millimeters. */
import type { Photo, YearChapter } from "./api";
import { LOCALE, t } from "./i18n";
import type { Frame } from "./pdf";
import { period, tripName } from "./trip-names";

export const MARGIN = 12;
export const GAP = 4;
/** Height of the title of a chapter, with the space below */
export const TITLE = 20;
const PER_PAGE = 4;

export const FORMATS = {
  landscape: { width: 297, height: 210 },
  square: { width: 210, height: 210 },
} as const;
export type Format = keyof typeof FORMATS;

/** Divides photos evenly, so that no page ends up with a single one left over. */
export function pagesOf<T>(photos: T[], most = PER_PAGE): T[][] {
  const count = Math.ceil(photos.length / most);
  return Array.from({ length: count }, (_, page) =>
    photos.slice(Math.round((page * photos.length) / count), Math.round(((page + 1) * photos.length) / count)),
  );
}

/**
 * Places photos in rows without cutting anything off. Tries each way to divide them into rows
 * and takes the one that fills most of the space.
 */
export function arrange(aspects: number[], space: Frame, gap = GAP): Frame[] {
  let best: Frame[] = [];
  let most = 0;
  // Each bit says whether a new row starts after this photo.
  for (let way = 0; way < 2 ** Math.max(0, aspects.length - 1); way++) {
    const rows: number[][] = [[]];
    aspects.forEach((aspect, index) => {
      rows.at(-1)?.push(aspect);
      if (index < aspects.length - 1 && (way >> index) & 1) rows.push([]);
    });
    const frames = placeRows(rows, space, gap);
    const filled = frames.reduce((sum, { width, height }) => sum + width * height, 0);
    if (filled > most) [best, most] = [frames, filled];
  }
  return best;
}

function placeRows(rows: number[][], space: Frame, gap: number): Frame[] {
  const gaps = gap * (rows.length - 1);
  // All rows would be as wide as the space.
  const heights = rows.map(
    (row) => (space.width - gap * (row.length - 1)) / row.reduce((sum, aspect) => sum + aspect, 0),
  );
  const shrink = Math.min(1, (space.height - gaps) / heights.reduce((sum, height) => sum + height, 0));
  const used = heights.reduce((sum, height) => sum + height * shrink, gaps);
  let y = space.y + (space.height - used) / 2;
  return rows.flatMap((row, index) => {
    const height = (heights[index] ?? 0) * shrink;
    const width = row.reduce((sum, aspect) => sum + aspect * height, gap * (row.length - 1));
    let x = space.x + (space.width - width) / 2;
    const frames = row.map((aspect) => {
      const frame = { x, y, width: aspect * height, height };
      x += frame.width + gap;
      return frame;
    });
    y += height + gap;
    return frames;
  });
}

/** Turned as in the app. Square if the size is not known. */
export function aspectOf([, , , , width, height]: Photo, rotation: number): number {
  if (!width || !height) return 1;
  return rotation % 180 ? height / width : width / height;
}

export function chapterName(chapter: YearChapter): string {
  if ("stops" in chapter) return tripName(chapter);
  if (!chapter.month) return t("More photos");
  return new Date(`${chapter.month}-15T12:00:00`).toLocaleDateString(LOCALE, { month: "long" });
}

export function chapterDates(chapter: YearChapter): string {
  return "stops" in chapter ? period(chapter.first, chapter.last) : "";
}

/** What somebody has changed in the suggestion. Stays on this device. */
export interface Picks {
  title?: string;
  /** Whether a photo is in the book, only where this differs from the suggestion at that time */
  photos: Record<string, boolean>;
}

const storageOf = (year: string, area: string) => `picstead-yearbook-${year}-${area}`;

export function loadPicks(year: string, area: string): Picks {
  try {
    const found = JSON.parse(localStorage.getItem(storageOf(year, area)) ?? "{}") as Partial<Picks>;
    return { ...found, photos: found.photos ?? {} };
  } catch {
    return { photos: {} };
  }
}

export function savePicks(year: string, area: string, picks: Picks): void {
  try {
    localStorage.setItem(storageOf(year, area), JSON.stringify(picks));
  } catch {
    // Without storage, they last as long as the page.
  }
}

export function chosenIn({ photos, chosen }: YearChapter, picks: Picks): Photo[] {
  const suggested = new Set(chosen);
  return photos.filter(([id]) => picks.photos[id] ?? suggested.has(id));
}
