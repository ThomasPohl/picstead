import { useCallback, useContext, useEffect, useState } from "preact/hooks";
import { ApiError, type Overview, type OwnPlace, api } from "./api";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { t } from "./i18n";
import { countryName, townName } from "./names";
import { useNotify } from "./notify";
import { PageHeader } from "./page-header";
import { RADII } from "./place-dialog";
import { MayChange } from "./rights";
import { EMPTY, searchAddress } from "./search";
import { Dialog } from "./selection";

export const PLACES = "#places";

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** Places such as "Home" that somebody has named */
export function PlacesPage({ areas, state, onError }: Props) {
  const edits = useEdits();
  const notify = useNotify();
  const mayChange = useContext(MayChange);
  const [places, setPlaces] = useState<OwnPlace[] | null>(null);
  const [problem, setProblem] = useState("");
  const [editing, setEditing] = useState<OwnPlace | null>(null);

  const load = useCallback(
    () =>
      api.ownPlaces().then(setPlaces, (error) => {
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      }),
    [onError],
  );
  useEffect(() => {
    if (state !== undefined) void load();
  }, [state, load]);

  async function save(place: OwnPlace, change: Partial<Pick<OwnPlace, "name" | "radius" | "areas">>) {
    try {
      await api.changeOwnPlace(place.id, { id: randomId(), ...change });
      const name = change.name ?? place.name;
      notify({ text: change.name ? t("“{name}” saved.", { name }) : t("“{name}” removed.", { name }) });
      setEditing(null);
      edits.collectionsChanged();
      await load();
    } catch (error) {
      notify({ text: errorText(error) });
    }
  }

  return (
    <main class="photos cameras" aria-busy={state !== undefined && !places && !problem}>
      <PageHeader title={t("My places")} back={["#collections", t("Collections")]} />
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem ||
          (places &&
            (mayChange
              ? t("Open a photo taken there and choose “Name this place” in its details. All photos around it then have this place.")
              : !places.length && t("No own places yet.")))}
      </p>
      <ul>
        {places?.map((place) => (
          <li key={place.id}>
            <span>
              <a href={searchAddress({ ...EMPTY, q: place.name })}>{place.name}</a>
              <small class="dim">{described(place)}</small>
            </span>
            {mayChange && (
              <button
                type="button"
                aria-label={t("Change {name}", { name: place.name })}
                onClick={() => setEditing(place)}
              >
                {t("Change")}
              </button>
            )}
          </li>
        ))}
      </ul>
      {editing && (
        <OwnPlaceDialog
          place={editing}
          areas={areas}
          onSave={(change) => save(editing, change)}
          onClose={() => setEditing(null)}
        />
      )}
    </main>
  );
}

function described({ near, country, radius, photos }: OwnPlace): string {
  const around = [townName(near), countryName(country)].filter(Boolean).join(", ");
  const reach = radius && t("within {distance}", { distance: distance(radius) });
  return [around, reach, count(photos, t("item"), t("items"))].filter(Boolean).join(" · ");
}

function distance(radius: number): string {
  return RADII.find(([meters]) => meters === radius)?.[1] ?? `${radius} m`;
}

interface DialogProps {
  place: OwnPlace;
  areas: Overview["areas"];
  onSave: (change: Partial<Pick<OwnPlace, "name" | "radius" | "areas">>) => Promise<void>;
  onClose: () => void;
}

function OwnPlaceDialog({ place, areas, onSave, onClose }: DialogProps) {
  const [name, setName] = useState(place.name);
  const [radius, setRadius] = useState(place.radius ?? 0);
  const [chosen, setChosen] = useState(place.areas);
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState(false);
  const radii = [...new Set([...RADII.map(([meters]) => meters), ...(place.radius ? [place.radius] : [])])];
  const save = async (change: Parameters<typeof onSave>[0]) => {
    setBusy(true);
    await onSave(change);
    setBusy(false);
  };

  if (removing) {
    return (
      <Dialog title={t("Remove “{name}”?", { name: place.name })} onClose={onClose}>
        <p>{t("The photos stay and show the town again.")}</p>
        <p class="choices">
          <button type="button" disabled={busy} onClick={() => setRemoving(false)}>
            {t("Cancel")}
          </button>
          <button type="button" class="danger" disabled={busy} onClick={() => void save({})}>
            {t("Remove")}
          </button>
        </p>
      </Dialog>
    );
  }
  return (
    <Dialog title={place.name} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save({ name: name.trim(), radius: radius || null, areas: chosen });
        }}
      >
        <label>
          {t("Name")}
          <input
            autocomplete="off"
            maxLength={100}
            value={name}
            onInput={(event) => setName(event.currentTarget.value)}
          />
        </label>
        <label>
          {t("Applies to")}
          <select value={radius} onChange={(event) => setRadius(Number(event.currentTarget.value))}>
            <option value={0}>{t("only photos chosen by hand")}</option>
            {radii.sort((one, other) => one - other).map((meters) => (
              <option key={meters} value={meters}>
                {t("all within")} {distance(meters)}
              </option>
            ))}
          </select>
        </label>
        {areas.length > 1 &&
          areas.map((area) => (
            <label key={area.id} class="check">
              <input
                type="checkbox"
                checked={chosen.includes(area.id)}
                onChange={(event) => {
                  const wanted = event.currentTarget.checked;
                  setChosen((old) => (wanted ? [...old, area.id] : old.filter((id) => id !== area.id)));
                }}
              />
              {t("In the area {area}", { area: area.name })}
            </label>
          ))}
        <p class="choices">
          <button type="button" disabled={busy} onClick={() => setRemoving(true)}>
            {t("Remove")}
          </button>
          <button type="submit" class="primary" disabled={busy || !name.trim() || !chosen.length}>
            {t("Save")}
          </button>
        </p>
      </form>
    </Dialog>
  );
}
