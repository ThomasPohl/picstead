import type { Cleanup } from "./api";
import { CLEANUP } from "./cleanup";
import { DATE_CONFLICTS } from "./date-conflicts";
import { count } from "./format";
import { IMPORT } from "./import-text";
import { reviewAddress } from "./review-page";

export interface Task {
  title: string;
  detail: string;
  /** What the button says */
  action: string;
  address: string;
  /** Some photos it is about */
  photos: string[];
}

const PREVIEWS = 4;

/** What waits for a decision. New kinds of decisions only need an entry here. */
export function tasksIn({ duplicates, versions, review, dates, imports }: Cleanup): Task[] {
  const tasks: Task[] = [];
  if (duplicates.total + versions.total) {
    const parts = [
      duplicates.total && `${count(duplicates.total, "Bild", "Bilder")} mehrfach vorhanden`,
      versions.total && `${count(versions.total, "Bild", "Bilder")} in mehreren Fassungen`,
    ];
    tasks.push({
      title: "Doppelte Bilder",
      detail: parts.filter(Boolean).join(", "),
      action: "Vergleichen",
      address: CLEANUP,
      photos: [...duplicates.groups, ...versions.groups]
        .flatMap(([first]) => first?.id ?? [])
        .slice(0, PREVIEWS),
    });
  }
  if (imports) {
    tasks.push({
      title: "Bilder übernehmen",
      detail: `${count(imports, "Export ist", "Exporte sind")} geprüft und ${imports === 1 ? "enthält" : "enthalten"} Neues`,
      action: "Ansehen",
      address: IMPORT,
      photos: [],
    });
  }
  if (dates) {
    tasks.push({
      title: "Widersprüchliches Datum",
      detail: `Bei ${count(dates, "Aufnahme", "Aufnahmen")} passen Kamera, Dateiname oder Ordner nicht zusammen`,
      action: "Klären",
      address: DATE_CONFLICTS,
      photos: [],
    });
  }
  if (review.blurry) {
    tasks.push({
      title: "Unscharfe Bilder",
      detail: count(review.blurry, "Vorschlag", "Vorschläge") + " zum Aussortieren",
      action: "Durchsehen",
      address: reviewAddress("blurry"),
      photos: [],
    });
  }
  if (review.screenshots) {
    tasks.push({
      title: "Screenshots",
      detail: count(review.screenshots, "Vorschlag", "Vorschläge") + " zum Aussortieren",
      action: "Durchsehen",
      address: reviewAddress("screenshots"),
      photos: [],
    });
  }
  return tasks;
}
