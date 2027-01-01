import { useEffect, useState } from "preact/hooks";
import { type Criteria, type Gaps, type Overview, api } from "./api";
import { count } from "./format";
import { EMPTY, searchAddress } from "./search";

const UNKNOWN = [
  ["undated", "ohne Datum", "date"],
  ["conflicts", "mit widersprüchlichem Datum", "conflict"],
  ["placeless", "ohne Ort", "place"],
  ["guessed", "mit geschätztem Ort", "guess"],
] as const satisfies [keyof Gaps, string, Criteria["unknown"]][];

/** What is missing in the photos of each area, with links to these photos */
export function GapsList({ areas, state, cleanup }: { areas: Overview["areas"]; state: string | undefined; cleanup: string }) {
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
      <h2>Was noch fehlt</h2>
      {gaps.map((gap) => {
        const known = UNKNOWN.filter(([field]) => gap[field]);
        return (
          <div key={gap.id}>
            {gaps.length > 1 && <h3>{areas.find(({ id }) => id === gap.id)?.name}</h3>}
            <ul>
              {known.map(([field, text, unknown]) => (
                <li key={field}>
                  <a href={searchAddress({ ...EMPTY, area: gap.id, unknown })}>
                    {count(gap[field], "Aufnahme", "Aufnahmen")} {text}
                  </a>
                  <span class="dim">{share(gap[field], gap.total)}</span>
                </li>
              ))}
              {gap.copies > 0 && (
                <li>
                  <a href={cleanup}>{count(gap.copies, "doppelte Datei", "doppelte Dateien")}</a>
                  <span class="dim">{share(gap.copies, gap.total)}</span>
                </li>
              )}
              {gap.unreadable > 0 && (
                <li>
                  <span>{count(gap.unreadable, "Datei ist", "Dateien sind")} nicht lesbar</span>
                </li>
              )}
              {!known.length && !gap.copies && !gap.unreadable && <li>Alle Angaben sind vollständig.</li>}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

function share(part: number, total: number): string {
  const percent = (100 * part) / total;
  return percent < 1 ? "unter 1 %" : `${Math.round(percent)} %`;
}
