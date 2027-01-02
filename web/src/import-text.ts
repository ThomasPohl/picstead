/** Texts for importing photos from a cloud */

import { ApiError, type ImportExport, type ImportRequest, type ImportResult } from "./api";
import { count, dateTime, errorText, fileSize } from "./format";

export const IMPORT = "#import";

/** In the order in which they are shown. The first two are copied. */
const RESULTS: [result: ImportResult, text: string][] = [
  ["new", "neu"],
  ["better", "größer als die vorhandene Fassung"],
  ["known", "schon genauso vorhanden"],
  ["version", "schon gleich gut oder besser vorhanden"],
  ["repeated", "mehrfach im Export"],
  ["companion", "Videos von Live Photos, deren Bild schon da ist"],
  ["deleted", "in der App gelöscht"],
  ["unreadable", "nicht lesbar"],
  ["imported", "schon übernommen"],
];

const PROBLEMS: Record<string, string> = {
  taken: "weil am Ziel etwas im Weg liegt",
  gone: "weil sie nicht mehr im Export liegen",
  changed: "weil sie sich inzwischen geändert haben",
  invalid: "weil der Name oder der Ordner nicht erlaubt ist",
  withdrawn: "weil jemand den Auftrag zurückgezogen hat",
  trashed: "weil das Bild im Papierkorb liegt",
  other: "weil sie gerade gesperrt sind",
};

const BLOCKED: Record<NonNullable<ImportRequest["blocked"]>, string> = {
  "read-only": "Der Lauf darf in diesem Ordner nicht schreiben. Die Anleitung erklärt, wie das geht.",
  unreachable: "Der Ordner oder der Export war nicht erreichbar.",
  locked: "Die Konfiguration erlaubt den Import hier nicht mehr.",
  full: "Auf dem Datenspeicher ist nicht genug Platz.",
};

const REFUSED: Record<string, string> = {
  outdated: "Das Ergebnis der Prüfung hat sich inzwischen geändert. Bitte sieh es dir noch einmal an.",
  waiting: "Für diesen Export wartet schon ein Auftrag.",
  nothing: "Es gibt nichts zu übernehmen.",
};

export function importProblem(error: unknown): string {
  return (error instanceof ApiError && REFUSED[error.code]) || errorText(error);
}

/** One line for each result that occurs */
export function resultLines({ results }: ImportExport): string[] {
  return RESULTS.flatMap(([result, text]) => {
    const found = results[result];
    return found ? [`${count(found.files, "Datei", "Dateien")} (${fileSize(found.size)}): ${text}`] : [];
  });
}

/** Files that no import copies, so that nobody misses them later. Empty if there are none. */
export function unknownText({ unknown }: ImportExport): string {
  const kinds = Object.entries(unknown);
  if (!kinds.length) return "";
  const total = kinds.reduce((sum, [, number]) => sum + number, 0);
  const names = kinds.map(([ending, number]) => `${number}-mal ${ending === "?" ? "ohne Endung" : ending}`);
  return `${count(total, "Datei bleibt", "Dateien bleiben")} im Export, weil Picstead das Format nicht kennt: ${names.join(", ")}.`;
}

/** Number and size of what would be copied */
export function wanted({ results }: ImportExport): { files: number; size: number } {
  const both = [results.new, results.better];
  return {
    files: both.reduce((sum, one) => sum + (one?.files ?? 0), 0),
    size: both.reduce((sum, one) => sum + (one?.size ?? 0), 0),
  };
}

/** What became of a request, one sentence each */
export function importText(request: ImportRequest): string[] {
  const { at, user, files, finished, withdrawn, blocked, copied, problems } = request;
  const start = `Import „${request.export}“ vom ${dateTime(at)} (${user})`;
  if (!finished) {
    const state = withdrawn
      ? "zurückgezogen, der nächste Lauf räumt auf."
      : files === null
        ? "wartet auf den nächsten Lauf."
        : `${copied} von ${count(files, "Datei", "Dateien")} übernommen. Der nächste Lauf macht weiter.`;
    return [`${start}: ${state}`, ...(blocked ? [BLOCKED[blocked]] : [])];
  }
  const { outdated, damaged, ...left } = problems;
  if (outdated) {
    return [`${start}: nicht ausgeführt.`, "Die Prüfung hatte inzwischen ein anderes Ergebnis. Bitte bestätige es neu."];
  }
  return [
    `${start}: ${count(copied, "Datei", "Dateien")} übernommen.`,
    ...(damaged
      ? [`${count(damaged, "Datei ist", "Dateien sind")} nicht wie im Export angekommen. Bitte den Datenspeicher prüfen.`]
      : []),
    ...Object.entries(left).map(
      ([problem, number]) =>
        `${count(number, "Datei wurde", "Dateien wurden")} nicht übernommen, ${PROBLEMS[problem] ?? PROBLEMS.other}.`,
    ),
  ];
}
