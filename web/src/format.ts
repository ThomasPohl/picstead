import { ApiError, type Overview, type Photo, UNDATED } from "./api";
import { LOCALE, t } from "./i18n";

export const number = new Intl.NumberFormat(LOCALE);

export function count(value: number, one: string, many: string): string {
  return `${number.format(value)} ${value === 1 ? one : many}`;
}

export function mediaSummary({ images, videos }: { images: number; videos: number }): string {
  const parts = [];
  if (images || !videos) parts.push(count(images, t("photo"), t("photos")));
  if (videos) parts.push(count(videos, t("video"), t("videos")));
  return parts.join(", ");
}

/** "2027-08" becomes "August 2027" */
export function monthName(month: string): string {
  if (month === UNDATED) return t("Without date");
  const [year = 0, number] = month.split("-").map(Number);
  if (!number) return t("{year}, month unknown", { year });
  // Noon on the 15th is the same month in every time zone.
  const date = new Date(year, number - 1, 15, 12);
  return date.toLocaleDateString(LOCALE, { month: "long", year: "numeric" });
}

export function monthNames(): string[] {
  const format = new Intl.DateTimeFormat(LOCALE, { month: "long" });
  return Array.from({ length: 12 }, (_, month) => format.format(new Date(2001, month, 15, 12)));
}

/** Only as precise as the source, which may be as short as "2027-08". */
export function takenAt(value: string): string {
  if (value !== UNDATED && value.endsWith("-00") && value.length < 10) return value.slice(0, 4);
  if (value.length < 10) return monthName(value);
  if (value.length > 10) {
    const time = new Date(value);
    return time.toLocaleString(LOCALE, { dateStyle: "long", timeStyle: "short" });
  }
  return new Date(`${value}T12:00:00`).toLocaleDateString(LOCALE, { dateStyle: "long" });
}

export function photoDate(photo: Photo): string {
  return takenAt(photo[1]);
}

/** How long ago a year is */
export function yearsAgo(years: number): string {
  return years === 1 ? t("One year ago") : t("{years} years ago", { years });
}

/** 75 seconds become "1:15" */
export function playTime(seconds: number): string {
  const whole = Math.max(1, Math.round(seconds));
  const [hours, minutes] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60];
  const rest = String(whole % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

export function fileSize(bytes: number): string {
  const [value, unit] =
    bytes < 1e6 ? [bytes / 1e3, "KB"] : bytes < 1e9 ? [bytes / 1e6, "MB"] : [bytes / 1e9, "GB"];
  const digits = value < 10 ? 1 : 0;
  return `${value.toLocaleString(LOCALE, { maximumFractionDigits: digits })} ${unit}`;
}

/** Description for screen readers */
export function photoName(photo: Photo): string {
  const [, , color, isVideo] = photo;
  const kind = isVideo ? t("Video") : color ? t("Picture") : t("Unreadable picture");
  const length = photo[7] ? t(" of {time} minutes", { time: playTime(photo[7]) }) : "";
  const stack = photo[8] ? t(", stack of {value} photos", { value: photo[8] }) : "";
  return `${kind}${length}, ${photoDate(photo)}${stack}`;
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString(LOCALE, { dateStyle: "medium", timeStyle: "short" });
}

/** "3. Dezember 2026" */
export function day(iso: string): string {
  return new Date(iso).toLocaleDateString(LOCALE, { dateStyle: "long" });
}

/** Today where the device is, not in Greenwich */
export function localDate(): string {
  const now = new Date();
  const parts = [now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0"));
  return [now.getFullYear(), ...parts].join("-");
}

export function runSummary(run: Overview["run"]): string {
  if (!run) return t("No index yet. The photos appear after the next run.");
  const when = dateTime(run.finished_at);
  switch (run.state) {
    case "ok":
      return t("As of {when}", { when });
    case "partial":
      return t("As of {when}. Some files follow in the next run.", { when });
    case "failed":
      return t("The run of {when} had a problem. This may be out of date.", { when });
  }
}

/** Favorites, albums, dates and everything else entered by hand */
export function copySummary({ at, failed }: NonNullable<Overview["logCopy"]>): string {
  const last = at ? t("Last complete: {date}.", { date: dateTime(at) }) : "";
  if (failed) return t("Own entries such as favorites cannot be backed up at the moment. {last}", { last }).trim();
  return at ? t("Own entries backed up: {date}", { date: dateTime(at) }) : t("Own entries: no copy yet.");
}

export function backupSummary({ at, late }: NonNullable<Overview["backup"]>): string {
  if (!at) return t("There is no sign of life yet from the backup of the photos.");
  return late ? t("The latest backup of the photos is from {date}.", { date: dateTime(at) }) : t("Backup of the photos: {date}", { date: dateTime(at) });
}

/** What somebody who manages Picstead should look at, the most important first */
export function warnings({ backup, logCopy, run, runLate }: Overview): string[] {
  return [
    ...(backup?.late ? [backupSummary(backup)] : []),
    ...(logCopy?.failed ? [copySummary(logCopy)] : []),
    ...(run && runLate && run.state !== "failed"
      ? [t("The latest run was on {date}. New photos are therefore missing.", { date: dateTime(run.finished_at) })]
      : []),
  ];
}

/** A short device name from the User-Agent, which is untrusted text and often misleading. */
export function deviceName(agent: string): string {
  const devices: [RegExp, string][] = [
    [/iPhone/, "iPhone"],
    [/iPad/, "iPad"],
    [/Android/, t("Android device")],
    [/Windows/, t("Windows PC")],
    [/Macintosh/, t("Mac or iPad")],
    [/Linux/, t("Linux device")],
  ];
  return devices.find(([pattern]) => pattern.test(agent))?.[1] ?? t("Unknown device");
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return t("Picstead cannot be reached at the moment.");
    if (error.status === 401) return t("The name or password is wrong.");
    if (error.status === 403) return t("Your account may not do this.");
    if (error.status === 429) {
      return t("Too many attempts. Please wait {count}.", { count: count(error.retryAfter || 30, t("second"), t("seconds")) });
    }
  }
  return t("That did not work. Please try again.");
}
