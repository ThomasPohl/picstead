import { ApiError, type Overview, type Photo, UNDATED } from "./api";

export const number = new Intl.NumberFormat("de-DE");

export function count(value: number, one: string, many: string): string {
  return `${number.format(value)} ${value === 1 ? one : many}`;
}

export function mediaSummary({ images, videos }: { images: number; videos: number }): string {
  const parts = [];
  if (images || !videos) parts.push(count(images, "Bild", "Bilder"));
  if (videos) parts.push(count(videos, "Video", "Videos"));
  return parts.join(", ");
}

/** "2027-08" becomes "August 2027" */
export function monthName(month: string): string {
  if (month === UNDATED) return "Ohne Datum";
  const [year, number] = month.split("-").map(Number);
  if (!number) return `${year}, Monat unbekannt`;
  // Noon on the 15th is the same month in every time zone.
  const date = new Date(year ?? 0, (number ?? 1) - 1, 15, 12);
  return date.toLocaleDateString("de-DE", { month: "long", year: "numeric" });
}

export function monthNames(): string[] {
  const format = new Intl.DateTimeFormat("de-DE", { month: "long" });
  return Array.from({ length: 12 }, (_, month) => format.format(new Date(2001, month, 15, 12)));
}

/** Only as precise as the source, which may be as short as "2027-08". */
export function takenAt(value: string): string {
  if (value !== UNDATED && value.endsWith("-00") && value.length < 10) return value.slice(0, 4);
  if (value.length < 10) return monthName(value);
  if (value.length > 10) {
    const time = new Date(value);
    return time.toLocaleString("de-DE", { dateStyle: "long", timeStyle: "short" });
  }
  return new Date(`${value}T12:00:00`).toLocaleDateString("de-DE", { dateStyle: "long" });
}

export function photoDate(photo: Photo): string {
  return takenAt(photo[1]);
}

/** How long ago a year is */
export function yearsAgo(years: number): string {
  return years === 1 ? "Vor einem Jahr" : `Vor ${years} Jahren`;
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
  return `${value.toLocaleString("de-DE", { maximumFractionDigits: digits })} ${unit}`;
}

/** Description for screen readers */
export function photoName(photo: Photo): string {
  const [, , color, isVideo] = photo;
  const kind = isVideo ? "Video" : color ? "Bild" : "Nicht lesbares Bild";
  const length = photo[7] ? ` von ${playTime(photo[7])} Minuten` : "";
  const stack = photo[8] ? `, Stapel mit ${photo[8]} Bildern` : "";
  return `${kind}${length}, ${photoDate(photo)}${stack}`;
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
}

/** "3. Dezember 2026" */
export function day(iso: string): string {
  return new Date(iso).toLocaleDateString("de-DE", { dateStyle: "long" });
}

/** Today where the device is, not in Greenwich */
export function localDate(): string {
  const now = new Date();
  const parts = [now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0"));
  return [now.getFullYear(), ...parts].join("-");
}

export function runSummary(run: Overview["run"]): string {
  if (!run) return "Noch kein Index. Die Bilder erscheinen nach dem nächsten Lauf.";
  const when = dateTime(run.finished_at);
  switch (run.state) {
    case "ok":
      return `Stand: ${when}`;
    case "partial":
      return `Stand: ${when}. Einige Dateien folgen beim nächsten Lauf.`;
    case "failed":
      return `Der Lauf vom ${when} hatte ein Problem. Der Stand kann veraltet sein.`;
  }
}

/** Favorites, albums, dates and everything else entered by hand */
export function copySummary({ at, failed }: NonNullable<Overview["logCopy"]>): string {
  const last = at ? `Zuletzt vollständig: ${dateTime(at)}.` : "";
  if (failed) return `Eigene Eingaben wie Favoriten lassen sich gerade nicht sichern. ${last}`.trim();
  return at ? `Eigene Eingaben gesichert: ${dateTime(at)}` : "Eigene Eingaben: noch keine Kopie.";
}

export function backupSummary({ at, late }: NonNullable<Overview["backup"]>): string {
  if (!at) return "Vom Backup der Fotos gibt es noch kein Lebenszeichen.";
  return late ? `Das letzte Backup der Fotos ist vom ${dateTime(at)}.` : `Backup der Fotos: ${dateTime(at)}`;
}

/** What somebody who manages Picstead should look at, the most important first */
export function warnings({ backup, logCopy, run, runLate }: Overview): string[] {
  return [
    ...(backup?.late ? [backupSummary(backup)] : []),
    ...(logCopy?.failed ? [copySummary(logCopy)] : []),
    ...(run && runLate && run.state !== "failed"
      ? [`Der letzte Lauf war am ${dateTime(run.finished_at)}. Neue Bilder fehlen deshalb.`]
      : []),
  ];
}

/** A short device name from the User-Agent, which is untrusted text and often misleading. */
export function deviceName(agent: string): string {
  const devices: [RegExp, string][] = [
    [/iPhone/, "iPhone"],
    [/iPad/, "iPad"],
    [/Android/, "Android-Gerät"],
    [/Windows/, "Windows-PC"],
    [/Macintosh/, "Mac oder iPad"],
    [/Linux/, "Linux-Gerät"],
  ];
  return devices.find(([pattern]) => pattern.test(agent))?.[1] ?? "Unbekanntes Gerät";
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return "Picstead ist gerade nicht erreichbar.";
    if (error.status === 401) return "Name oder Passwort stimmt nicht.";
    if (error.status === 429) {
      return `Zu viele Versuche. Bitte ${count(error.retryAfter || 30, "Sekunde", "Sekunden")} warten.`;
    }
  }
  return "Das hat nicht geklappt. Bitte versuche es noch einmal.";
}
