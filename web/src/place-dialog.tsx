import { createPortal } from "preact/compat";
import { useEffect, useState } from "preact/hooks";
import { type NewPlace, type Photo, type Town, api } from "./api";
import { withStacks } from "./date-dialog";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { useNotify } from "./notify";
import { positionOf } from "./position";
import { Dialog } from "./selection";
import { t } from "./i18n";
import { countryName, townName } from "./names";

/** Numbers of places made by hand start here, see backend/service/locations.py */
const FIRST_OWN = 2 ** 40;
/** A house with its garden, and the position of a phone is not exact either. */
const USUAL_RADIUS = 200;
const PAUSE = 200; // milliseconds after the last letter
export const RADII: [number, string][] = [
  [100, "100 m"],
  [200, "200 m"],
  [500, "500 m"],
  [1000, "1 km"],
  [2000, "2 km"],
  [5000, "5 km"],
];

/** Saves the town of these photos and offers to take it back. Resolves to whether it worked. */
export function usePlaceChange() {
  const edits = useEdits();
  const notify = useNotify();
  return async (photos: Photo[], town: Town | NewPlace | null, refresh: () => void): Promise<boolean> => {
    const failed = (error: unknown) => notify({ text: errorText(error) });
    try {
      const all = await withStacks(photos);
      const undo = await edits.changePlace(all, town && "id" in town ? town.id : town);
      const what = count(all.length, t("item"), t("items"));
      notify({
        text: town
          ? t("{what} with place {name}.{value}", { what, name: "id" in town ? townName(town.name) : town.name, value: "radius" in town ? t(" It also applies to the surroundings.") : "" })
          : t("Own place of {what} removed.", { what }),
        undo: () => void undo().then(refresh, failed),
      });
      refresh();
      return true;
    } catch (error) {
      failed(error);
      return false;
    }
  };
}

interface Props {
  /** Where the photo was taken, as text */
  position?: string | undefined;
  /** Whether to ask for a name for this very position at once */
  naming?: boolean;
  onTown: (town: Town | NewPlace | null) => Promise<void>;
  onClose: () => void;
}

/** Towns whose names start with a text, null while nobody has asked for any */
function useTowns(wanted: string): { towns: Town[] | null; problem: string } {
  const [towns, setTowns] = useState<Town[] | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    setProblem("");
    if (wanted.length < 2) {
      setTowns(null);
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      api.towns(wanted).then(
        (found) => current && setTowns(found),
        (error) => current && setProblem(errorText(error)),
      );
    }, PAUSE);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [wanted]);
  return { towns, problem };
}

/** Asks for a town by its name */
export function PlaceDialog({ position, naming = false, onTown, onClose }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(naming);
  const wanted = text.trim();
  const { towns, problem } = useTowns(wanted);

  async function save(town: Town | NewPlace | null) {
    setBusy(true);
    await onTown(town);
    setBusy(false);
  }

  if (creating) {
    return (
      <NewPlaceDialog
        start={wanted}
        position={position}
        busy={busy}
        onPlace={save}
        onClose={naming ? onClose : () => setCreating(false)}
      />
    );
  }
  return createPortal(
    <Dialog title={t("Set place")} onClose={onClose}>
      <form onSubmit={(event) => event.preventDefault()}>
        <label>
          {t("Town or municipality")}
          <input
            type="search"
            autocomplete="off"
            maxLength={100}
            placeholder={t("e.g. Hallstatt")}
            value={text}
            onInput={(event) => setText(event.currentTarget.value)}
          />
        </label>
      </form>
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (towns && !towns.length && t("No place with this name found."))}
      </p>
      <TownList towns={towns} busy={busy} onTown={save} />
      <p class="choices">
        {towns && (
          <button type="button" disabled={busy} onClick={() => setCreating(true)}>
            {t("Add “{name}”", { name: wanted })}
          </button>
        )}
        <button type="button" disabled={busy} onClick={() => void save(null)}>
          {t("Remove own place")}
        </button>
      </p>
    </Dialog>,
    document.body,
  );
}

function TownList({
  towns,
  busy,
  onTown,
}: { towns: Town[] | null; busy: boolean; onTown: (town: Town) => Promise<void> }) {
  return (
    <ul>
      {towns?.map((town) => (
        <li key={town.id}>
          <button type="button" disabled={busy} onClick={() => void onTown(town)}>
            {townName(town.name)}
            <small class="dim">{[town.near && t("near {near}", { near: townName(town.near) }), countryName(town.country)].filter(Boolean).join(", ")}</small>
          </button>
        </li>
      ))}
    </ul>
  );
}

interface NewPlaceProps {
  start: string;
  position?: string | undefined;
  busy: boolean;
  onPlace: (place: NewPlace) => Promise<void>;
  onClose: () => void;
}

/** For villages that the list does not know. The map needs to know roughly where they are. */
function NewPlaceDialog({ start, position: taken, busy, onPlace, onClose }: NewPlaceProps) {
  const [name, setName] = useState(start);
  const [where, setWhere] = useState(taken ?? "");
  const [radius, setRadius] = useState(taken ? USUAL_RADIUS : 0);
  const position = positionOf(where);
  const { towns, problem } = useTowns(position ? "" : where.trim());
  const own = name.trim();
  return createPortal(
    <Dialog title={t("New place")} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (own && position) void onPlace({ name: own, ...position, ...(radius && { radius }) });
        }}
      >
        <label>
          {t("Name")}
          <input
            autocomplete="off"
            maxLength={100}
            placeholder={t("e.g. Home, Grandma's or School")}
            value={name}
            onInput={(event) => setName(event.currentTarget.value)}
          />
        </label>
        <label>
          {t("Neighboring place or coordinates")}
          <input
            type="search"
            autocomplete="off"
            maxLength={100}
            placeholder={t("e.g. Hallstatt or 47.56, 13.65")}
            value={where}
            onInput={(event) => setWhere(event.currentTarget.value)}
          />
        </label>
        <p class="dim">
          {taken && where === taken
            ? t("These are the coordinates of this item.")
            : t("The place appears there on the map. Coordinates are more precise, map apps usually show them after a long press on the spot.")}
        </p>
        {position && (
          <label>
            {t("Applies to")}
            <select
              value={radius}
              onChange={(event) => setRadius(Number(event.currentTarget.value))}
            >
              <option value={0}>{t("only this selection")}</option>
              {RADII.map(([meters, text]) => (
                <option key={meters} value={meters}>
                  {t("all within")} {text}
                </option>
              ))}
            </select>
          </label>
        )}
        {position && radius > 0 && (
          <p class="dim">
            {t("Future items also get this place if their coordinates fit and they are in the same area.")}
          </p>
        )}
        {position && (
          <button type="submit" class="primary" disabled={busy || !own}>
            {t("Save")}
          </button>
        )}
      </form>
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (towns && !towns.length && t("No place with this name found."))}
      </p>
      <TownList
        // Places made by hand are no good neighbors, their position may be a guess.
        towns={own ? (towns?.filter(({ id }) => id < FIRST_OWN) ?? null) : null}
        busy={busy}
        onTown={({ id }) => onPlace({ name: own, near: id })}
      />
    </Dialog>,
    document.body,
  );
}
