import { useEffect, useLayoutEffect, useState } from "preact/hooks";
import {
  ApiError,
  type DateConflict,
  type DateConflicts,
  type DateRule,
  type Overview,
  type TakenSource,
  api,
} from "./api";
import { datesText, ruleText, rulesFor, settledBy, sourceName } from "./date-conflicts";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { useNotify } from "./notify";
import { PageHeader } from "./page-header";
import { EMPTY, searchAddress } from "./search";
import { useTiles } from "./tiles-hook";

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index and every change of a date */
  state: string | undefined;
  onChanged: () => Promise<void>;
  onError: (error: unknown) => void;
}

/** Which date is right if camera, file name and folder contradict each other? */
export function DateConflictsPage({ areas, state, onChanged, onError }: Props) {
  const edits = useEdits();
  const notify = useNotify();
  const [found, setFound] = useState<DateConflicts | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  useLayoutEffect(() => window.scrollTo(0, 0), []);
  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.dateConflicts().then(
      (loaded) => {
        if (!current) return;
        setFound(loaded);
        setProblem("");
      },
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      },
    );
    return () => {
      current = false;
    };
  }, [state, onError]);
  const tiles = useTiles(
    found?.run,
    found?.groups.flatMap(({ covers }) => covers) ?? [],
  );

  /** Says what happened and offers to take it back, if there is a way. */
  async function act(change: () => Promise<{ text: string; undo: () => Promise<void> }>) {
    setBusy(true);
    try {
      const { text, undo } = await change();
      const back = () =>
        undo().then(onChanged, (error: unknown) => notify({ text: errorText(error) }));
      notify({ text, undo: () => void back() });
      await onChanged();
    } catch (error) {
      notify({ text: errorText(error) });
      // A part of it may have worked.
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  const setRules = async (rules: DateRule[], active: boolean) => {
    for (const rule of rules) await api.changeDateRule({ ...rule, id: randomId(), active });
  };

  const changeRules = (rules: DateRule[], active: boolean) =>
    act(async () => {
      await setRules(rules, active);
      const text = `${rules.map(ruleText).join(", ")}: ${active ? "gilt ab jetzt" : "gilt nicht mehr"}.`;
      return { text, undo: () => setRules(rules, !active) };
    });

  const decide = (group: DateConflict, source: TakenSource) =>
    act(async () => {
      const { changed, undo } = await edits.changeDates(group.photos, { source });
      return { text: `Datum von ${count(changed, "Aufnahme", "Aufnahmen")} festgelegt.`, undo };
    });

  const areaName = (id: string) => areas.find((area) => area.id === id)?.name ?? "";
  return (
    <main class="tasks" aria-busy={!found && !problem && state !== undefined}>
      <PageHeader title="Widersprüchliches Datum" back={["#aufgaben", "Aufgaben"]} />
      <p class="dim">
        Hier nennen Kamera, Dateiname oder Ordner sehr verschiedene Tage. Wähle, was stimmt. Die Dateien
        selbst bleiben unverändert.
      </p>
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      {found && (
        <p role="status">
          {found.total
            ? `${count(found.total, "Aufnahme", "Aufnahmen")} in ${count(found.groups.length + found.more, "Gruppe", "Gruppen")}.`
            : "Kein Datum ist widersprüchlich."}
        </p>
      )}
      {found && found.rules.length > 0 && (
        <section>
          <h2>Regeln</h2>
          <ul>
            {found.rules.map((rule) => (
              <li key={`${rule.area}/${rule.prefer}/${rule.over}`}>
                <span>
                  <b>{ruleText(rule)}</b>
                  {areas.length > 1 && <small class="dim">{areaName(rule.area)}</small>}
                </span>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`Regel entfernen: ${ruleText(rule)}`}
                  onClick={() => void changeRules([rule], false)}
                >
                  Entfernen
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {found?.groups.map((group) => (
        <Group
          key={group.photos[0]}
          group={group}
          settles={(source) => settledBy(found.groups, group, source)}
          area={areas.length > 1 ? areaName(group.area) : ""}
          tiles={tiles}
          busy={busy}
          onDecide={(source) => void decide(group, source)}
          onRules={(rules) => void changeRules(rules, true)}
        />
      ))}
      {found && found.more > 0 && (
        <p class="dim">{count(found.more, "weitere Gruppe folgt", "weitere Gruppen folgen")} danach.</p>
      )}
    </main>
  );
}

interface GroupProps {
  group: DateConflict;
  /** How many of the waiting photos a rule for this source would settle */
  settles: (source: TakenSource) => number;
  /** Empty if there is only one */
  area: string;
  tiles: ReadonlyMap<string, string>;
  busy: boolean;
  onDecide: (source: TakenSource) => void;
  onRules: (rules: DateRule[]) => void;
}

function Group({ group, settles, area, tiles, busy, onDecide, onRules }: GroupProps) {
  const edits = useEdits();
  const [always, setAlways] = useState(false);
  const current = group.choices.find(({ source }) => source === group.source);
  const details = [area, count(group.photos.length, "Aufnahme", "Aufnahmen"), group.camera];
  return (
    <section class="task">
      <h2>{group.folder || "Ohne Ordner"}</h2>
      <p class="dim">{details.filter(Boolean).join(" · ")}</p>
      <div class="covers">
        {group.covers.map((photo) => (
          <span key={photo}>
            {tiles.get(photo) && (
              <img
                src={tiles.get(photo)}
                alt=""
                style={{ transform: `rotate(${edits.get(photo).rotation}deg)` }}
              />
            )}
          </span>
        ))}
      </div>
      <div class="dates" role="group" aria-label={`Richtiges Datum für ${group.folder || "diese Aufnahmen"}`}>
        {group.choices.map((choice) => {
          const rules = rulesFor(group, choice.source);
          return (
            <button
              key={choice.source}
              type="button"
              disabled={busy || (always && !rules.length)}
              onClick={() => (always ? onRules(rules) : onDecide(choice.source))}
            >
              <b>{sourceName(choice.source)}</b>
              <span>{datesText(choice)}</span>
              {choice.source === group.source && <small class="dim">Gilt im Moment</small>}
              {always && (
                <small class="dim">
                  {rules.length
                    ? `Klärt ${count(settles(choice.source), "Aufnahme", "Aufnahmen")}`
                    : "Als Regel nicht möglich"}
                </small>
              )}
            </button>
          );
        })}
      </div>
      <label class="check">
        <input
          type="checkbox"
          checked={always}
          onChange={(event) => setAlways(event.currentTarget.checked)}
        />
        Als Regel, auch für alle anderen und künftigen Aufnahmen{area && ` in „${area}“`}
      </label>
      {current && (
        <p>
          <a
            href={searchAddress({
              ...EMPTY,
              area: group.area,
              camera: group.camera ?? "",
              unknown: "conflict",
              first: current.first.slice(0, 10),
              last: current.last.slice(0, 10),
            })}
          >
            Einzeln ansehen oder Uhrzeit verschieben
          </a>
        </p>
      )}
    </section>
  );
}
