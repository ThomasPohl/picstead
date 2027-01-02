/** Texts for deleting files for good */

import { ApiError, type TrashRequest } from "./api";
import { count, dateTime, errorText } from "./format";
import { t } from "./i18n";

const PROBLEMS: Record<string, string> = {
  gone: t("because they are not at their location any more"),
  changed: t("because they have changed in the meantime"),
  invalid: t("because the name or the folder is not allowed"),
  withdrawn: t("because somebody has restored them"),
  early: t("because they have not been in the trash long enough"),
};
const OTHER = t("because they are locked at the moment");

const BLOCKED: Record<NonNullable<TrashRequest["blocked"]>, string> = {
  "read-only": t("The run may not write to this folder. The manual explains how to allow it."),
  unreachable: t("The folder could not be reached."),
  full: t("There is no space left on the storage."),
  locked: t("The configuration does not allow deleting here any more."),
};

const REFUSED: Record<string, string> = {
  outdated: t("The trash has changed in the meantime. Please look at it again."),
  waiting: t("A request is already waiting for this area."),
  nothing: t("There is nothing to delete."),
};

export function trashProblem(error: unknown): string {
  return (error instanceof ApiError && REFUSED[error.code]) || errorText(error);
}

/** What became of a request, one sentence each */
export function trashText({ at, user, files, finished, blocked, deleted, problems }: TrashRequest): string[] {
  const start = t("Deletion of {date} ({user})", { date: dateTime(at), user });
  if (!finished) {
    return [
      t("{start}: {count} for the next run.", { start, count: count(files - deleted, t("file waits"), t("files wait")) }),
      ...(blocked ? [BLOCKED[blocked]] : []),
    ];
  }
  return [
    t("{start}: {deleted} deleted.", { start, deleted: count(deleted, t("file"), t("files")) }),
    ...Object.entries(problems).map(
      ([problem, number]) =>
        t("{number} in place {value}.", { number: count(number, t("file stayed"), t("files stayed")), value: PROBLEMS[problem] ?? OTHER }),
    ),
  ];
}

/** Whether identical files remain */
export function lastText(photos: number, last: number): string {
  if (!last) return t("For each of them, there is still an identical file in this area.");
  if (last === photos) return t("After that, {value} nowhere in this area any more.", { value: photos === 1 ? t("it is") : t("they are") });
  return t("After that, {last} of them will be nowhere in this area any more.", { last: count(last, t("photo"), t("photos")) });
}
