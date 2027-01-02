/** Texts for importing photos from a cloud */

import { ApiError, type ImportExport, type ImportRequest, type ImportResult } from "./api";
import { count, dateTime, errorText, fileSize } from "./format";
import { t } from "./i18n";

export const IMPORT = "#import";

/** In the order in which they are shown. The first two are copied. */
const RESULTS: [result: ImportResult, text: string][] = [
  ["new", t("new")],
  ["better", t("larger than the existing version")],
  ["known", t("already present exactly like this")],
  ["version", t("already present just as good or better")],
  ["repeated", t("several times in the export")],
  ["companion", t("videos of Live Photos whose photo is already there")],
  ["deleted", t("deleted in the app")],
  ["unreadable", t("unreadable")],
  ["imported", t("already imported")],
];

const PROBLEMS: Record<string, string> = {
  taken: t("because something is in the way at the destination"),
  gone: t("because they are not in the export any more"),
  changed: t("because they have changed in the meantime"),
  invalid: t("because the name or the folder is not allowed"),
  withdrawn: t("because somebody has withdrawn the request"),
  trashed: t("because the photo is in the trash"),
};
const OTHER = t("because they are locked at the moment");

const BLOCKED: Record<NonNullable<ImportRequest["blocked"]>, string> = {
  "read-only": t("The run may not write to this folder. The manual explains how to allow it."),
  unreachable: t("The folder or the export could not be reached."),
  locked: t("The configuration does not allow the import here any more."),
  full: t("There is not enough space on the storage."),
};

const REFUSED: Record<string, string> = {
  outdated: t("The result of the check has changed in the meantime. Please look at it again."),
  waiting: t("A request is already waiting for this export."),
  nothing: t("There is nothing to import."),
};

export function importProblem(error: unknown): string {
  return (error instanceof ApiError && REFUSED[error.code]) || errorText(error);
}

/** One line for each result that occurs */
export function resultLines({ results }: ImportExport): string[] {
  return RESULTS.flatMap(([result, text]) => {
    const found = results[result];
    return found ? [`${count(found.files, t("file"), t("files"))} (${fileSize(found.size)}): ${text}`] : [];
  });
}

/** Files that no import copies, so that nobody misses them later. Empty if there are none. */
export function unknownText({ unknown }: ImportExport): string {
  const kinds = Object.entries(unknown);
  if (!kinds.length) return "";
  const total = kinds.reduce((sum, [, number]) => sum + number, 0);
  const names = kinds.map(([ending, number]) => t("{number} × {value}", { number, value: ending === "?" ? t("without extension") : ending }));
  return t("{total} in the export because Picstead does not know the format: {names}.", { total: count(total, t("file remains"), t("files remain")), names: names.join(", ") });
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
  const start = t("Import “{export}” of {date} ({user})", { export: request.export, date: dateTime(at), user });
  if (!finished) {
    const state = withdrawn
      ? t("withdrawn, the next run cleans up.")
      : files === null
        ? t("waits for the next run.")
        : t("{copied} of {files} imported. The next run continues.", { copied, files: count(files, t("file"), t("files")) });
    return [`${start}: ${state}`, ...(blocked ? [BLOCKED[blocked]] : [])];
  }
  const { outdated, damaged, ...left } = problems;
  if (outdated) {
    return [t("{start}: not carried out.", { start }), t("The check has had a different result in the meantime. Please confirm it again.")];
  }
  return [
    t("{start}: {copied} imported.", { start, copied: count(copied, t("file"), t("files")) }),
    ...(damaged
      ? [t("{damaged} different from the export after copying. Please check the storage.", { damaged: count(damaged, t("file is"), t("files are")) })]
      : []),
    ...Object.entries(left).map(
      ([problem, number]) =>
        t("{number} not imported {value}.", { number: count(number, t("file was"), t("files were")), value: PROBLEMS[problem] ?? OTHER }),
    ),
  ];
}
