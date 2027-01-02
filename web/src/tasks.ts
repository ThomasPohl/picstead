import type { Cleanup } from "./api";
import { CLEANUP } from "./cleanup";
import { DATE_CONFLICTS } from "./date-conflicts";
import { count } from "./format";
import { IMPORT } from "./import-text";
import { reviewAddress } from "./review-page";
import { t } from "./i18n";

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
export function tasksIn({ duplicates, versions, review, dates, imports }: Cleanup, mayDelete = true): Task[] {
  const tasks: Task[] = [];
  if (mayDelete && duplicates.total + versions.total) {
    const parts = [
      duplicates.total && t("{total} present more than once", { total: count(duplicates.total, t("photo"), t("photos")) }),
      versions.total && t("{total} in several versions", { total: count(versions.total, t("photo"), t("photos")) }),
    ];
    tasks.push({
      title: t("Duplicate photos"),
      detail: parts.filter(Boolean).join(", "),
      action: t("Compare"),
      address: CLEANUP,
      photos: [...duplicates.groups, ...versions.groups]
        .flatMap(([first]) => first?.id ?? [])
        .slice(0, PREVIEWS),
    });
  }
  if (imports) {
    tasks.push({
      title: t("Import photos"),
      detail: t("{imports} checked and {value} something new", { imports: count(imports, t("export is"), t("exports are")), value: imports === 1 ? t("contains") : t("contain") }),
      action: t("View"),
      address: IMPORT,
      photos: [],
    });
  }
  if (dates) {
    tasks.push({
      title: t("Conflicting date"),
      detail: t("For {dates}, camera, file name or folder do not agree", { dates: count(dates, t("item"), t("items")) }),
      action: t("Clarify"),
      address: DATE_CONFLICTS,
      photos: [],
    });
  }
  if (mayDelete && review.blurry) {
    tasks.push({
      title: t("Blurry photos"),
      detail: count(review.blurry, t("suggestion"), t("suggestions")) + t(" to sort out"),
      action: t("Look through"),
      address: reviewAddress("blurry"),
      photos: [],
    });
  }
  if (mayDelete && review.screenshots) {
    tasks.push({
      title: t("Screenshots"),
      detail: count(review.screenshots, t("suggestion"), t("suggestions")) + t(" to sort out"),
      action: t("Look through"),
      address: reviewAddress("screenshots"),
      photos: [],
    });
  }
  return tasks;
}
