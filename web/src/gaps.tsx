import { useEffect, useState } from "preact/hooks";
import { type Criteria, type Gaps, type Overview, api } from "./api";
import { count } from "./format";
import { EMPTY, searchAddress } from "./search";
import { t } from "./i18n";

const UNKNOWN = [
  ["undated", t("without date"), "date"],
  ["conflicts", t("with conflicting date"), "conflict"],
  ["placeless", t("without place"), "place"],
  ["guessed", t("with estimated place"), "guess"],
] as const satisfies [keyof Gaps, string, Criteria["unknown"]][];

/** What is missing in the photos of each area, with links to these photos */
export function GapsList({ areas, state }: { areas: Overview["areas"]; state: string | undefined }) {
  const [gaps, setGaps] = useState<Gaps[]>([]);
  useEffect(() => {
    let current = true;
    // Only an extra, so problems stay quiet.
    api.gaps().then((found) => current && setGaps(found), () => {});
    return () => {
      current = false;
    };
  }, [state]);
  if (!gaps.length) return null;
  return (
    <section class="gaps">
      <h2>{t("What is still missing")}</h2>
      {gaps.map((gap) => {
        const known = UNKNOWN.filter(([field]) => gap[field]);
        return (
          <div key={gap.id}>
            {gaps.length > 1 && <h3>{areas.find(({ id }) => id === gap.id)?.name}</h3>}
            <ul>
              {known.map(([field, text, unknown]) => (
                <li key={field}>
                  <a href={searchAddress({ ...EMPTY, area: gap.id, unknown })}>
                    {count(gap[field], t("item"), t("items"))} {text}
                  </a>
                  <span class="dim">{share(gap[field], gap.total)}</span>
                </li>
              ))}
              {gap.unreadable > 0 && (
                <li>
                  <span>{count(gap.unreadable, t("file is"), t("files are"))} {t("not readable")}</span>
                </li>
              )}
              {!known.length && !gap.unreadable && <li>{t("All details are complete.")}</li>}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

function share(part: number, total: number): string {
  const percent = (100 * part) / total;
  return percent < 1 ? t("less than 1%") : `${Math.round(percent)} %`;
}
