/** Texts for sorting photos into folders */

import { ApiError, type SortRequest } from "./api";
import { count, dateTime, errorText } from "./format";

const PROBLEMS: Record<string, string> = {
  taken: "weil am Ziel schon eine Datei mit diesem Namen liegt",
  gone: "weil sie nicht mehr am alten Ort liegen",
  changed: "weil sie sich inzwischen geändert haben",
  invalid: "weil der Name oder der Ordner nicht erlaubt ist",
  withdrawn: "weil du es zurückgezogen hast",
  other: "weil sie gerade gesperrt sind",
};

const BLOCKED: Record<NonNullable<SortRequest["blocked"]>, string> = {
  "read-only": "Der Lauf darf in diesem Ordner nicht schreiben. Die Anleitung erklärt, wie das geht.",
  unreachable: "Der Ordner war nicht erreichbar.",
  full: "Auf dem Datenspeicher ist kein Platz mehr.",
  locked: "Die Konfiguration erlaubt das Einsortieren hier nicht mehr.",
};

const REFUSED: Record<string, string> = {
  outdated: "Die Vorschau hat sich inzwischen geändert. Bitte sieh sie dir noch einmal an.",
  waiting: "Für diesen Bereich wartet schon ein Auftrag.",
  nothing: "Es gibt nichts zu verschieben.",
  undone: "Das wurde schon rückgängig gemacht.",
};

export function sortProblem(error: unknown): string {
  return (error instanceof ApiError && REFUSED[error.code]) || errorText(error);
}

/** What became of a request, one sentence each */
export function requestText({ at, user, action, files, finished, blocked, moved, problems }: SortRequest): string[] {
  const what = action === "undo" ? "Rückgängig" : "Einsortieren";
  const start = `${what} vom ${dateTime(at)} (${user})`;
  if (!finished) {
    return [
      `${start}: ${count(files, "Datei wartet", "Dateien warten")} auf den nächsten Lauf.`,
      ...(blocked ? [BLOCKED[blocked]] : []),
    ];
  }
  return [
    `${start}: ${count(moved, "Datei", "Dateien")} verschoben.`,
    ...Object.entries(problems).map(
      ([problem, number]) =>
        `${count(number, "Datei blieb", "Dateien blieben")} liegen, ${PROBLEMS[problem] ?? PROBLEMS.other}.`,
    ),
  ];
}
