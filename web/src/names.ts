/** Names of contents, towns and countries. The service knows them in German. */
import { language } from "./i18n";

type Names = Record<"contents" | "towns" | "countries", Record<string, string>>;

let english: Names | undefined;

/** Before the first picture is drawn. Without the file, the German names remain. */
export async function loadNames(): Promise<void> {
  if (language === "en") english = await import("./data/english.json").then((file) => file.default, () => undefined);
}

function named(kind: keyof Names, name: string): string {
  const known = english?.[kind];
  return known && Object.hasOwn(known, name) ? (known[name] ?? name) : name;
}

export const contentName = (name: string) => named("contents", name);
export const townName = (name: string) => named("towns", name);
export const countryName = (name: string) => named("countries", name);
