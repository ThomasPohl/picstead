/** Names and dates for suggested trips */

import type { Trip } from "./api";
import { LOCALE, language, t } from "./i18n";
import { countryName, townName } from "./names";

const MOST_NAMES = 3;
/** Leaves room for the months. An album may have 100 characters. */
const LONGEST_PLACES = 60;

/** "Bergen, Geiranger and Oslo" */
export function enumerate(names: string[]): string {
  return new Intl.ListFormat(LOCALE, { type: "conjunction" }).format(names);
}

/** Only a proposal. Whoever makes an album of it can choose another name. */
export function tripName({ kind, stops }: Pick<Trip, "kind" | "stops">): string {
  const towns = [...new Set(stops.map(([town]) => townName(town)))];
  const visited = stops.map(([, country]) => countryName(country)).filter(Boolean);
  // The port at home is not what the trip was about.
  const abroad = visited.slice(1).filter((country) => country !== visited[0]);
  const atHome = abroad.length && visited.filter((country) => country === visited[0]).length === 1;
  const countries = [...new Set(atHome ? abroad : visited)];
  const prefix = { cruise: t("Cruise"), tour: t("Round trip"), stay: "" }[kind];
  if (kind === "stay" || (kind === "tour" && towns.length <= MOST_NAMES)) {
    return enumerate(towns.slice(0, MOST_NAMES));
  }
  const where = countries.length && countries.length <= MOST_NAMES ? countries : towns.slice(0, 2);
  return `${prefix} ${enumerate(where)}`;
}

/** The name with month and year, because people often return to a place: "Bergen, July 2027" */
export function albumName(trip: Pick<Trip, "kind" | "stops" | "first" | "last">): string {
  const [from, to] = [trip.first, trip.last].map((day) => new Date(`${day}T12:00:00`)) as [Date, Date];
  const months = new Intl.DateTimeFormat(LOCALE, { month: "long", year: "numeric" })
    .formatRange(from, to)
    // Some browsers use narrow spaces, which nobody finds with the keyboard.
    .replace(/\s/gu, " ");
  return `${tripName(trip).slice(0, LONGEST_PLACES)}, ${months}`;
}

/** "1 to 9 July 2027" */
export function period(first: string, last: string): string {
  const [from, to] = [first, last].map((day) => new Date(`${day}T12:00:00`)) as [Date, Date];
  const text = (date: Date, options: Intl.DateTimeFormatOptions) =>
    date.toLocaleDateString(LOCALE, options);
  const whole: Intl.DateTimeFormatOptions = { day: "numeric", month: "long", year: "numeric" };
  if (first === last) return text(to, whole);
  const start =
    from.getFullYear() !== to.getFullYear()
      ? text(from, whole)
      : from.getMonth() !== to.getMonth()
        ? text(from, { day: "numeric", month: "long" })
        : language === "de"
          ? `${from.getDate()}.`
          : String(from.getDate());
  return t("{start} to {to}", { start, to: text(to, whole) });
}
