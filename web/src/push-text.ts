/**
 * What a notification says. Only its subject comes from the service, see
 * backend/src/picstead/service/notifications.py.
 *
 * The service worker has to be a single file, so it cannot share i18n.ts with the app. This is
 * the only place where both languages stand next to each other.
 */

interface Message {
  body: string;
  /** Page to open */
  page: string;
}

const MESSAGES: Record<string, { en: string; de: string; page: string }> = {
  "run-failed": {
    en: "The nightly run had problems. The log has the details.",
    de: "Der nächtliche Lauf hatte Probleme. Einzelheiten stehen im Protokoll.",
    page: "#admin",
  },
  "run-late": {
    en: "The nightly run has not finished for days.",
    de: "Der nächtliche Lauf ist seit Tagen nicht durchgelaufen.",
    page: "#admin",
  },
  "backup-late": {
    en: "The last backup of the photos is too old.",
    de: "Die letzte Sicherung der Fotos ist zu alt.",
    page: "#account",
  },
  memories: {
    en: "There are photos of this day from earlier years.",
    de: "Es gibt Fotos von diesem Tag aus früheren Jahren.",
    page: "#",
  },
  test: {
    en: "Notifications work on this device.",
    de: "Mitteilungen funktionieren auf diesem Gerät.",
    page: "#account",
  },
};

/** Something has to appear in any case, otherwise browsers withdraw the permission. */
export function messageOf(data: string): Message {
  let about = "";
  let language = "en";
  try {
    const found = JSON.parse(data) as { about?: unknown; language?: unknown } | null;
    about = String(found?.about);
    language = String(found?.language);
  } catch {
    // From a newer version, or damaged
  }
  const known = Object.hasOwn(MESSAGES, about) ? MESSAGES[about] : undefined;
  const german = language === "de";
  if (!known) return { body: german ? "Es gibt etwas Neues." : "There is something new.", page: "#" };
  return { body: german ? known.de : known.en, page: known.page };
}
