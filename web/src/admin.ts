/** Texts for managing Picstead */

import { ApiError, type RestoreTest, type RunState } from "./api";
import { count, dateTime, errorText, number } from "./format";

const PROBLEMS: Record<string, string> = {
  locked: "Bitte gib oben dein Passwort noch einmal ein.",
  password: "Das Passwort stimmt nicht.",
  exists: "Diesen Namen gibt es schon.",
  account: "Der Name oder das Passwort ist nicht erlaubt. Ein Passwort braucht 10 Zeichen.",
  self: "Das geht nicht mit dem eigenen Konto.",
  member: "Eine ausgewählte Person gibt es nicht mehr.",
  foreign: "Nur die Personen, die den Speicherort sehen, können ihn ändern.",
  outside: "Dieser Ordner ist nicht für Bilder freigegeben.",
  overlap: "Der Ordner überschneidet sich mit einem anderen Speicherort.",
  own: "Diesen Ordner benutzt Picstead selbst.",
  missing: "Der Ordner ist gerade nicht erreichbar.",
  unknown: "Das gibt es nicht mehr. Bitte lade die Seite neu.",
  running: "Es läuft schon ein Lauf.",
  fixed: "Das lässt die Konfigurationsdatei nicht zu.",
};

export function problemText(error: unknown): string {
  return (error instanceof ApiError && PROBLEMS[error.code]) || errorText(error);
}

/** What the latest trial with files from the backup has shown, one sentence each */
export function restoreText(test: RestoreTest): string[] {
  const { at, passed, areas, same, different, unreadable, unknown, missing } = test;
  const where = areas.length ? ` aus ${areas.join(" und ")}` : "";
  const files = (value: number) => count(value, "Datei", "Dateien");
  return [
    `Probe-Rücksicherung vom ${dateTime(at)} ${passed ? "bestanden" : "nicht bestanden"}: ${files(same)}${where} ${same === 1 ? "stimmt" : "stimmen"} mit dem Bestand überein.`,
    different && `${files(different)} ${different === 1 ? "hat" : "haben"} einen anderen Inhalt.`,
    unreadable && `${files(unreadable)} ${unreadable === 1 ? "lässt" : "lassen"} sich nicht lesen.`,
    missing && `${files(missing)} aus denselben Ordnern ${missing === 1 ? "fehlt" : "fehlen"} in der Rücksicherung.`,
    unknown && `${files(unknown)} ${unknown === 1 ? "ist" : "sind"} Picstead unbekannt.`,
  ].filter((text) => typeof text === "string");
}

export const CHANGES: Record<string, string> = {
  "user-add": "Benutzer angelegt",
  "user-remove": "Benutzer gelöscht",
  password: "Passwort neu gesetzt",
  "admin-on": "Verwaltung erlaubt",
  "admin-off": "Verwaltung entzogen",
  "area-add": "Speicherort hinzugefügt",
  "area-change": "Speicherort geändert",
  "area-remove": "Speicherort entfernt",
  run: "Lauf angefordert",
};

const STEPS: Record<string, string> = {
  list: "Sucht neue Dateien",
  move: "Sortiert Dateien ein",
  delete: "Leert den Papierkorb",
  import: "Übernimmt Bilder aus einem Export",
  "import-check": "Prüft einen Export",
  read: "Liest Dateien ein",
  sort: "Ordnet Orte und Daten zu",
  compare: "Vergleicht ähnliche Bilder",
  versions: "Vergleicht ähnliche Bilder",
  sharpness: "Prüft die Schärfe",
  metadata: "Liest Metadaten",
  faces: "Sucht Gesichter",
  contents: "Erkennt Bildinhalte",
  meters: "Liest Zählerstände",
  videos: "Wandelt Videos um",
  "hand-over": "Übergibt Ergebnisse",
};

export function progressText(running: NonNullable<RunState["running"]>): string {
  const step = STEPS[running.step ?? ""] ?? "Bereitet sich vor";
  const where = running.area ? ` in ${running.area}` : "";
  const how = running.total
    ? `: ${number.format(running.done ?? 0)} von ${number.format(running.total)}`
    : "";
  return `Lauf aktiv. ${step}${where}${how}`;
}

export function runText(run: RunState["runs"][number]): string {
  const when = dateTime(run.finished_at);
  switch (run.state) {
    case "ok":
      return `${when}: vollständig`;
    case "partial":
      return `${when}: einige Dateien folgen beim nächsten Lauf`;
    case "failed":
      return `${when}: mit Problemen, siehe Protokoll`;
  }
}
