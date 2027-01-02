import { t } from "./i18n";

const MANUAL = "https://github.com/ThomasPohl/picstead/blob/main/docs/raspberry-pi.md";

/** The sections of the manual that the app links to. Their headings must keep these names. */
export const SECTIONS = {
  write: "if-the-run-may-not-write",
  ai: "connecting-ai-programs-mcp",
  updating: "updating",
};

export function ManualLink({ section, text }: { section: keyof typeof SECTIONS; text: string }) {
  return (
    <a href={`${MANUAL}#${SECTIONS[section]}`} target="_blank" rel="noreferrer">
      {text}
    </a>
  );
}

/** Below a request that waits because the run lacks the right to write */
export function WriteHelp({ blocked }: { blocked: string | null }) {
  if (blocked !== "read-only") return null;
  return (
    <p>
      <ManualLink section="write" text={t("How to allow it, in the manual")} />
    </p>
  );
}
