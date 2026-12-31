import { ApiError, type Overview, type YearCount } from "./api";

const number = new Intl.NumberFormat("de-DE");

export function count(value: number, one: string, many: string): string {
  return `${number.format(value)} ${value === 1 ? one : many}`;
}

export function yearSummary({ images, videos }: YearCount): string {
  const parts = [];
  if (images || !videos) parts.push(count(images, "Bild", "Bilder"));
  if (videos) parts.push(count(videos, "Video", "Videos"));
  return parts.join(", ");
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
}

export function runSummary(run: Overview["run"]): string {
  if (!run) return "Noch kein Lauf. Neue Bilder erscheinen nach dem ersten Lauf.";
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
