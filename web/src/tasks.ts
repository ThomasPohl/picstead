import type { Cleanup } from "./api";
import { CLEANUP } from "./cleanup";
import { count } from "./format";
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
export function tasksIn({ duplicates, versions, review }: Cleanup): Task[] {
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
