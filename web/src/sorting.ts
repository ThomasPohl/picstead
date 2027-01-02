/** Texts for sorting photos into folders */

import { ApiError, type SortRequest } from "./api";
import { count, dateTime, errorText } from "./format";
import { t } from "./i18n";

const PROBLEMS: Record<string, string> = {
  taken: t("because a file with this name is already at the destination"),
  gone: t("because they are not at the old location any more"),
  changed: t("because they have changed in the meantime"),
  invalid: t("because the name or the folder is not allowed"),
  withdrawn: t("because you have withdrawn it"),
};
const OTHER = t("because they are locked at the moment");

const BLOCKED: Record<NonNullable<SortRequest["blocked"]>, string> = {
  "read-only": t("The run may not write to this folder. The manual explains how to allow it."),
  unreachable: t("The folder could not be reached."),
  full: t("There is no space left on the storage."),
  locked: t("The configuration does not allow sorting here any more."),
};

const REFUSED: Record<string, string> = {
  outdated: t("The preview has changed in the meantime. Please look at it again."),
  waiting: t("A request is already waiting for this area."),
  nothing: t("There is nothing to move."),
  undone: t("This has already been undone."),
};

export function sortProblem(error: unknown): string {
  return (error instanceof ApiError && REFUSED[error.code]) || errorText(error);
}

/** What became of a request, one sentence each */
export function requestText({ at, user, action, files, finished, blocked, moved, problems }: SortRequest): string[] {
  const what = action === "undo" ? t("Undo") : t("Sort into folders");
  const start = t("{what} of {date} ({user})", { what, date: dateTime(at), user });
  if (!finished) {
    return [
      t("{start}: {files} for the next run.", { start, files: count(files, t("file waits"), t("files wait")) }),
      ...(blocked ? [BLOCKED[blocked]] : []),
    ];
  }
  return [
    t("{start}: {moved} moved.", { start, moved: count(moved, t("file"), t("files")) }),
    ...Object.entries(problems).map(
      ([problem, number]) =>
        t("{number} in place {value}.", { number: count(number, t("file stayed"), t("files stayed")), value: PROBLEMS[problem] ?? OTHER }),
    ),
  ];
}
