import type { DateConflict, DateRule, TakenSource } from "./api";
import { takenAt } from "./format";
import { t } from "./i18n";

export const DATE_CONFLICTS = "#dates";

const NAMES: Record<TakenSource, string> = {
  exif: t("Camera"),
  video: t("Camera"),
  filename: t("File name"),
  container: t("Video file"),
  export: t("Google Photos"),
  folder: t("Folder name"),
  file: t("Modification date"),
};

export function sourceName(source: TakenSource): string {
  return NAMES[source];
}

/** "14 August 2020 to 16 August 2020". The time of day does not matter here. */
export function datesText({ first, last }: { first: string; last: string }): string {
  const [from, to] = [takenAt(first.slice(0, 10)), takenAt(last.slice(0, 10))];
  return from === to ? from : t("{from} to {to}", { from, to });
}

/** The rules that decide this conflict the same way from now on. None if no rule can do that. */
export function rulesFor({ area, source, against }: DateConflict, chosen: TakenSource): DateRule[] {
  if (chosen === source) return against.map((over) => ({ area, prefer: source, over }));
  return against.includes(chosen) ? [{ area, prefer: chosen, over: source }] : [];
}

export function ruleText({ prefer, over }: DateRule): string {
  return t("{prefer} before {over}", { prefer: sourceName(prefer), over: sourceName(over) });
}

/** How many of the photos that wait for a decision a rule would settle */
export function settledBy(groups: DateConflict[], group: DateConflict, chosen: TakenSource): number {
  const settled = groups.filter(
    ({ area, source, against }) =>
      area === group.area &&
      source === group.source &&
      (chosen === source
        ? against.every((other) => group.against.includes(other))
        : against.includes(chosen)),
  );
  return settled.reduce((sum, { photos }) => sum + photos.length, 0);
}
