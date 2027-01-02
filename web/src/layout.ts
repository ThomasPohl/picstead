/** Geometry of the timeline. Pure functions, so that only visible photos need elements. */

export const GAP = 2;
export const HEADER = 48;
const SPACE_BELOW = 20;

export interface Section {
  month: string;
  count: number;
  /** Position of the first photo of this month within its year */
  offset: number;
  top: number;
  height: number;
}

export interface Layout {
  sections: Section[];
  columns: number;
  /** Distance from one row to the next */
  row: number;
  height: number;
}

export function createLayout(
  months: [month: string, count: number][],
  columns: number,
  width: number,
): Layout {
  const row = (width - (columns - 1) * GAP) / columns + GAP;
  const sections: Section[] = [];
  let top = 0;
  let offset = 0;
  let year = "";
  for (const [month, count] of months) {
    if (month.slice(0, 4) !== year) {
      year = month.slice(0, 4);
      offset = 0;
    }
    const height = HEADER + Math.ceil(count / columns) * row + SPACE_BELOW;
    sections.push({ month, count, offset, top, height });
    top += height;
    offset += count;
  }
  return { sections, columns, row, height: top };
}

/** Index of the section at a height. The nearest one if there is none. */
export function sectionAt({ sections }: Layout, y: number): number {
  let low = 0;
  let high = sections.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if ((sections[middle]?.top ?? 0) <= y) low = middle;
    else high = middle - 1;
  }
  return low;
}

export interface Range {
  section: Section;
  /** Photos from `first` up to, but not including, `end`. Always whole rows. */
  first: number;
  end: number;
}

export function visibleRanges(layout: Layout, top: number, bottom: number): Range[] {
  const ranges: Range[] = [];
  const { sections, columns, row } = layout;
  for (let index = sectionAt(layout, top); index < sections.length; index++) {
    const section = sections[index];
    if (!section || section.top >= bottom) break;
    const start = section.top + HEADER;
    const first = Math.max(0, Math.floor((top - start) / row)) * columns;
    const end = Math.min(section.count, Math.max(0, Math.ceil((bottom - start) / row)) * columns);
    ranges.push({ section, first: Math.min(first, end), end });
  }
  return ranges;
}

/** The photo at a height, and how far the height lies below the top of its row. */
export interface Anchor {
  month: string;
  photo: number;
  rest: number;
}

export function anchorAt(layout: Layout, y: number): Anchor | null {
  const section = layout.sections[sectionAt(layout, y)];
  if (!section) return null;
  const rows = Math.max(0, Math.floor((y - section.top - HEADER) / layout.row));
  const photo = Math.min(section.count - 1, rows * layout.columns);
  const top = section.top + HEADER + Math.floor(photo / layout.columns) * layout.row;
  return { month: section.month, photo, rest: (y - top) / layout.row };
}

export function anchorTop(layout: Layout, anchor: Anchor): number {
  const section = layout.sections.find(({ month }) => month === anchor.month);
  if (!section) return 0;
  const row = Math.floor(Math.min(anchor.photo, section.count - 1) / layout.columns);
  return section.top + HEADER + (row + anchor.rest) * layout.row;
}

/** A photo by month and number within the month */
export interface Position {
  month: string;
  index: number;
}

/** The photo before (-1) or after (1) another one, also across months. */
export function neighbor(
  { sections }: Layout,
  { month, index }: Position,
  step: -1 | 1,
): Position | null {
  const current = sections.findIndex((section) => section.month === month);
  const section = sections[current];
  if (!section) return null;
  const next = index + step;
  if (next >= 0 && next < section.count) return { month, index: next };
  const other = sections[current + step];
  return other ? { month: other.month, index: step > 0 ? 0 : other.count - 1 } : null;
}

/** Where the next photo is once this one is gone, or the one before it at the very end */
export function afterRemoval(layout: Layout, position: Position): Position | null {
  const next = neighbor(layout, position, 1);
  return next?.month === position.month ? position : (next ?? neighbor(layout, position, -1));
}

export function exists({ sections }: Layout, { month, index }: Position): boolean {
  return index < (sections.find((section) => section.month === month)?.count ?? 0);
}

/** Scroll position that shows a photo, or null if it is already visible. */
export function scrollTo(
  layout: Layout,
  { month, index }: Position,
  top: number,
  screen: number,
): number | null {
  const row = anchorTop(layout, { month, photo: index, rest: 0 });
  if (row >= top + HEADER && row + layout.row <= top + screen) return null;
  return row - (screen - layout.row) / 2;
}
