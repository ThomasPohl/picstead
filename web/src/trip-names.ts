/** Names and dates for suggested trips */

import type { Trip } from "./api";

const MOST_NAMES = 3;

/** "Bergen, Geiranger und Oslo" */
export function enumerate(names: string[]): string {
  return new Intl.ListFormat("de-DE", { type: "conjunction" }).format(names);
}

/** Only a proposal. Whoever makes an album of it can choose another name. */
export function tripName({ kind, stops }: Pick<Trip, "kind" | "stops">): string {
  const towns = [...new Set(stops.map(([town]) => town))];
  const visited = stops.map(([, country]) => country).filter(Boolean);
  // The port at home is not what the trip was about.
  const abroad = visited.slice(1).filter((country) => country !== visited[0]);
  const atHome = abroad.length && visited.filter((country) => country === visited[0]).length === 1;
  const countries = [...new Set(atHome ? abroad : visited)];
  const prefix = { cruise: "Kreuzfahrt", tour: "Rundreise", stay: "" }[kind];
  if (kind === "stay" || (kind === "tour" && towns.length <= MOST_NAMES)) {
    return enumerate(towns.slice(0, MOST_NAMES));
  }
  const where = countries.length && countries.length <= MOST_NAMES ? countries : towns.slice(0, 2);
  return `${prefix} ${enumerate(where)}`;
}

/** "1. bis 9. Juli 2027" */
export function period(first: string, last: string): string {
  const [from, to] = [first, last].map((day) => new Date(`${day}T12:00:00`)) as [Date, Date];
  const text = (date: Date, options: Intl.DateTimeFormatOptions) =>
    date.toLocaleDateString("de-DE", options);
  const whole: Intl.DateTimeFormatOptions = { day: "numeric", month: "long", year: "numeric" };
  const start =
    from.getFullYear() !== to.getFullYear()
      ? text(from, whole)
      : from.getMonth() !== to.getMonth()
        ? text(from, { day: "numeric", month: "long" })
        : `${from.getDate()}.`;
  return `${start} bis ${text(to, whole)}`;
}
