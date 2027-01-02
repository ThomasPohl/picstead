/** Texts for managing Picstead */

import { ApiError, type RestoreTest, type RunState } from "./api";
import { count, dateTime, errorText, number } from "./format";
import { t } from "./i18n";

const PROBLEMS: Record<string, string> = {
  locked: t("Please enter your password again above."),
  password: t("The password is wrong."),
  exists: t("This name exists already."),
  account: t("The name or the password is not allowed. A password needs 10 characters."),
  self: t("This is not possible with your own account."),
  member: t("A chosen person does not exist any more."),
  foreign: t("Only the people who see the storage location can change it."),
  outside: t("This folder is not allowed for photos."),
  overlap: t("The folder overlaps with another storage location."),
  own: t("Picstead uses this folder itself."),
  missing: t("The folder cannot be reached at the moment."),
  unknown: t("This does not exist any more. Please reload the page."),
  running: t("A run is active already."),
  fixed: t("The configuration file does not allow this."),
};

export function problemText(error: unknown): string {
  return (error instanceof ApiError && PROBLEMS[error.code]) || errorText(error);
}

/** What the latest trial with files from the backup has shown, one sentence each */
export function restoreText(test: RestoreTest): string[] {
  const { at, passed, areas, same, different, unreadable, unknown, missing } = test;
  const where = areas.length ? t(" from {names}", { names: areas.join(t(" and ")) }) : "";
  const matching = count(same, t("file{where} matches the library.", { where }), t("files{where} match the library.", { where }));
  return [
    passed
      ? t("Trial restore of {date} passed: {files}", { date: dateTime(at), files: matching })
      : t("Trial restore of {date} failed: {files}", { date: dateTime(at), files: matching }),
    different && count(different, t("file has different content."), t("files have different content.")),
    unreadable && count(unreadable, t("file cannot be read."), t("files cannot be read.")),
    missing &&
      count(missing, t("file from the same folders is missing in the restored copy."), t("files from the same folders are missing in the restored copy.")),
    unknown && count(unknown, t("file is unknown to Picstead."), t("files are unknown to Picstead.")),
  ].filter((text) => typeof text === "string");
}

export const CHANGES: Record<string, string> = {
  "user-add": t("User created"),
  "user-remove": t("User deleted"),
  password: t("Password set anew"),
  "admin-on": t("Administration allowed"),
  "admin-off": t("Administration withdrawn"),
  "meters-on": t("Meters switched on"),
  "meters-off": t("Meters switched off"),
  "edits-on": t("Changing allowed"),
  "edits-off": t("Changing forbidden"),
  "deletes-on": t("Deleting allowed"),
  "deletes-off": t("Deleting forbidden"),
  "area-add": t("Storage location added"),
  "area-change": t("Storage location changed"),
  "area-remove": t("Storage location removed"),
  run: t("Run requested"),
};

const STEPS: Record<string, string> = {
  list: t("Looks for new files"),
  move: t("Sorts files into folders"),
  delete: t("Empties the trash"),
  import: t("Imports photos from an export"),
  "import-check": t("Checks an export"),
  read: t("Reads files"),
  sort: t("Assigns places and dates"),
  entries: t("Writes entries next to the photos"),
  compare: t("Compares similar photos"),
  versions: t("Compares similar photos"),
  sharpness: t("Checks the sharpness"),
  metadata: t("Reads metadata"),
  faces: t("Looks for faces"),
  contents: t("Recognizes contents"),
  meters: t("Reads meters"),
  videos: t("Converts videos"),
  "hand-over": t("Hands over results"),
};

export function progressText(running: NonNullable<RunState["running"]>): string {
  const step = STEPS[running.step ?? ""] ?? t("Gets ready");
  const where = running.area ? t(" in {area}", { area: running.area }) : "";
  const how = running.total
    ? t(": {number} of {total}", { number: number.format(running.done ?? 0), total: number.format(running.total) })
    : "";
  return t("Run active. {step}{where}{how}", { step, where, how });
}

export function runText(run: RunState["runs"][number]): string {
  const when = dateTime(run.finished_at);
  switch (run.state) {
    case "ok":
      return t("{when}: complete", { when });
    case "partial":
      return t("{when}: some files follow in the next run", { when });
    case "failed":
      return t("{when}: with problems, see the log", { when });
  }
}
