/** Texts for deleting files for good */

import { ApiError, type TrashRequest } from "./api";
import { count, dateTime, errorText } from "./format";

const PROBLEMS: Record<string, string> = {
  gone: "weil sie nicht mehr an ihrem Ort liegen",
  changed: "weil sie sich inzwischen geändert haben",
  invalid: "weil der Name oder der Ordner nicht erlaubt ist",
  withdrawn: "weil jemand sie zurückgeholt hat",
  early: "weil sie noch nicht lange genug im Papierkorb liegen",
  other: "weil sie gerade gesperrt sind",
};

const BLOCKED: Record<NonNullable<TrashRequest["blocked"]>, string> = {
  "read-only": "Der Lauf darf in diesem Ordner nicht schreiben. Die Anleitung erklärt, wie das geht.",
  unreachable: "Der Ordner war nicht erreichbar.",
  full: "Auf dem Datenspeicher ist kein Platz mehr.",
  locked: "Die Konfiguration erlaubt das Löschen hier nicht mehr.",
};

const REFUSED: Record<string, string> = {
  outdated: "Der Papierkorb hat sich inzwischen geändert. Bitte sieh ihn dir noch einmal an.",
  waiting: "Für diesen Bereich wartet schon ein Auftrag.",
  nothing: "Es gibt nichts zu löschen.",
};

export function trashProblem(error: unknown): string {
  return (error instanceof ApiError && REFUSED[error.code]) || errorText(error);
}

/** What became of a request, one sentence each */
export function trashText({ at, user, files, finished, blocked, deleted, problems }: TrashRequest): string[] {
  const start = `Löschen vom ${dateTime(at)} (${user})`;
  if (!finished) {
    return [
      `${start}: ${count(files - deleted, "Datei wartet", "Dateien warten")} auf den nächsten Lauf.`,
      ...(blocked ? [BLOCKED[blocked]] : []),
    ];
  }
  return [
    `${start}: ${count(deleted, "Datei", "Dateien")} gelöscht.`,
    ...Object.entries(problems).map(
      ([problem, number]) =>
        `${count(number, "Datei blieb", "Dateien blieben")} liegen, ${PROBLEMS[problem] ?? PROBLEMS.other}.`,
    ),
  ];
}

/** Whether identical files remain */
export function lastText(photos: number, last: number): string {
  if (!last) return "Von jedem gibt es in diesem Bereich noch eine gleiche Datei.";
  if (last === photos) return `Danach gibt es ${photos === 1 ? "es" : "sie"} in diesem Bereich nirgends mehr.`;
  return `${count(last, "Bild", "Bilder")} davon gibt es danach nirgends mehr in diesem Bereich.`;
}
