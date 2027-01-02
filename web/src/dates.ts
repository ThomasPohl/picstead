/** Dates as people enter them: in parts, of which only the year is needed. */

import { UNDATED } from "./api";
import { count } from "./format";
import { t } from "./i18n";

export interface DateParts {
  year: string;
  month: string;
  day: string;
  /** "15:30" */
  time: string;
}

/** The parts of a date like "2005-08-14T15:30:00", without leading zeros. Unknown ones are empty. */
export function partsOf(value: string): DateParts {
  if (value === UNDATED) return { year: "", month: "", day: "", time: "" };
  const part = (start: number, end: number) => String(Number(value.slice(start, end)) || "");
  return { year: value.slice(0, 4), month: part(5, 7), day: part(8, 10), time: value.slice(11, 16) };
}

/** Like the service writes them: "2005-00" if only the year is known. null if this is no date. */
export function dateOf({ year, month, day, time }: DateParts): string | null {
  if (!/^\d{4}$/.test(year.trim())) return null;
  const number = Number(year);
  if (number < 1800 || number > new Date().getFullYear() + 1) return null;
  const two = (value: string) => value.padStart(2, "0");
  if (!month) return `${number}-00`;
  if (!day) return `${number}-${two(month)}`;
  // The day before the first of the next month
  if (Number(day) > new Date(number, Number(month), 0).getDate()) return null;
  return `${number}-${two(month)}-${two(day)}${time ? `T${time}:00` : ""}`;
}

/** Whether two dates are so different that one of them is probably wrong, see backend/conflicts.py */
export function farApart(first: string, second: string, exact = false): boolean {
  const day = (value: string) => {
    const { year, month, day } = partsOf(value);
    return Date.UTC(Number(year), Number(month || 1) - 1, Number(day || 1)) / 86_400_000;
  };
  return Math.abs(day(first) - day(second)) > (exact ? 1 : 31);
}

/** Whether a source names the day itself. Folders may cover a whole journey. */
export function isExact(source: string | null): boolean {
  return source !== null && ["hand", "exif", "video", "filename"].includes(source);
}

/** The minutes between two dates with a time. null if one of them is not complete. */
export function minutesBetween(from: string, to: string): number | null {
  const minute = (value: string) =>
    /^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(value) ? Date.parse(`${value.slice(0, 16)}:00Z`) / 60_000 : Number.NaN;
  const difference = minute(to) - minute(from);
  return Number.isNaN(difference) ? null : difference;
}

/** "1 day and 2 hours later" */
export function shiftText(minutes: number): string {
  const size = Math.abs(minutes);
  const parts = (
    [
      [Math.floor(size / 1440), t("day"), t("days")],
      [Math.floor(size / 60) % 24, t("hour"), t("hours")],
      [size % 60, t("minute"), t("minutes")],
    ] as const
  )
    .filter(([amount]) => amount)
    .map(([amount, one, many]) => count(amount, one, many));
  const last = parts.pop();
  const text = parts.length && last ? t("{names} and {last}", { names: parts.join(", "), last }) : last;
  return `${text} ${minutes > 0 ? t("later") : t("earlier")}`;
}
