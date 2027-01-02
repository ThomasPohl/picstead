/**
 * The app speaks English and German. The English text in the code is also the key of its
 * translation in de.ts, and the compiler reports every text that is missing there.
 *
 * The language is chosen before anything is drawn and only changes with a reload, so texts
 * may also be constants.
 */
import type { ComponentChildren } from "preact";
import { de } from "./de";

export type Language = "en" | "de";
export type Text = keyof typeof de;
type Names<T extends string> = T extends `${string}{${infer Name}}${infer Rest}` ? Name | Names<Rest> : never;
type Values<T extends string, V> = [Names<T>] extends [never] ? [] : [Record<Names<T>, V>];

export const LANGUAGES: readonly (readonly [Language, string])[] = [
  ["en", "English"],
  ["de", "Deutsch"],
];
const STORAGE = "picstead-language";

/** The choice made on this device, otherwise the language of the browser */
export function preferred(stored: string | null, browser: string): Language {
  if (stored === "en" || stored === "de") return stored;
  return /^de\b/i.test(browser) ? "de" : "en";
}

function stored(): string | null {
  try {
    return localStorage.getItem(STORAGE);
  } catch {
    return null;
  }
}

export const language = preferred(stored(), globalThis.navigator?.language ?? "");
/** For numbers and dates */
export const LOCALE = { en: "en-GB", de: "de-DE" }[language];

export function choose(next: Language): void {
  try {
    localStorage.setItem(STORAGE, next);
  } catch {
    return; // Without storage, the language of the browser stays.
  }
  location.reload();
}

/** A text in the chosen language. Values replace their names in braces. */
export function t<T extends Text>(text: T, ...[values]: Values<T, string | number>): string {
  const names: Record<string, string | number> = values ?? {};
  return translated(text).replace(/\{(\w+)\}/g, (_, name: string) => String(names[name]));
}

/** The same for values that are elements, such as links */
export function rich<T extends Text>(text: T, ...[values]: Values<T, ComponentChildren>): ComponentChildren[] {
  const names: Record<string, ComponentChildren> = values ?? {};
  // Every second part is a name, because the group is part of the result.
  return translated(text)
    .split(/\{(\w+)\}/)
    .map((part, index) => (index % 2 ? names[part] : part));
}

function translated(text: Text): string {
  return language === "de" ? de[text] : text;
}
