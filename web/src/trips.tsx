import { useCallback, useContext, useEffect, useState } from "preact/hooks";
import { ApiError, type Trip, api } from "./api";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { count, errorText, localDate } from "./format";
import { useNotify } from "./notify";
import { MayChange } from "./rights";
import { EMPTY, searchAddress } from "./search";
import { albumName, enumerate, period } from "./trip-names";
import { useTiles } from "./tiles-hook";
import { t } from "./i18n";
import { townName } from "./names";

const FIRST = 2;
const MOST_STOPS = 6;

interface Props {
  state: string | undefined;
  areas: Map<string, string>;
  /** Below the title. With it, the page stays open after saving. */
  hint?: string;
  onError: (error: unknown) => void;
}

/** Trips that could become albums. Above the albums, and nothing without suggestions. */
export function Trips({ state, areas, hint, onError }: Props) {
  const edits = useEdits();
  const notify = useNotify();
  const [found, setFound] = useState<{ run: string; trips: Trip[] } | null>(null);
  const [all, setAll] = useState(false);
  const { collectionVersion } = edits;

  const load = useCallback(
    () =>
      api.trips(localDate()).then(setFound, (error) => {
        // The albums are more important, so other problems stay quiet.
        if (error instanceof ApiError && error.status === 401) onError(error);
      }),
    [onError],
  );
  useEffect(() => {
    if (state !== undefined) void load();
  }, [state, collectionVersion, load]);

  const trips = found?.trips ?? [];
  const shown = all ? trips : trips.slice(0, FIRST);
  const tiles = useTiles(
    found?.run,
    shown.flatMap(({ covers }) => covers),
  );
  if (!useContext(MayChange) || !trips.length) return null;

  async function save(trip: Trip, name: string) {
    const album = randomId();
    await edits.changeAlbum(album, "create", { name, photos: await api.tripPhotos(trip.id) });
    notify({ text: t("Album “{name}” created.", { name }), undo: () => void undo(() => edits.changeAlbum(album, "delete")) });
    if (!hint) location.hash = searchAddress({ ...EMPTY, album });
  }

  async function refuse(trip: Trip) {
    await api.refuseTrip(trip.id, { id: randomId(), refused: true });
    await load();
    const back = async () => {
      await api.refuseTrip(trip.id, { id: randomId(), refused: false });
      await load();
    };
    notify({ text: t("This trip will not be suggested any more."), undo: () => void undo(back) });
  }

  async function undo(action: () => Promise<void>) {
    try {
      await action();
    } catch (error) {
      notify({ text: errorText(error) });
    }
  }

  return (
    <section class="trips">
      <h2>{t("Trips and outings detected")}</h2>
      {hint && <p class="dim">{hint}</p>}
      {shown.map((trip) => (
        <Suggestion
          key={trip.id}
          trip={trip}
          area={areas.size > 1 ? areas.get(trip.area) : undefined}
          tiles={tiles}
          onSave={(name) => save(trip, name)}
          onRefuse={() => refuse(trip)}
        />
      ))}
      {trips.length > shown.length && (
        <p>
          <button type="button" onClick={() => setAll(true)}>
            {t("Show {trips}", { trips: count(trips.length - shown.length, t("more trip"), t("more trips")) })}
          </button>
        </p>
      )}
    </section>
  );
}

interface SuggestionProps {
  trip: Trip;
  area: string | undefined;
  tiles: Map<string, string>;
  onSave: (name: string) => Promise<void>;
  onRefuse: () => Promise<void>;
}

function Suggestion({ trip, area, tiles, onSave, onRefuse }: SuggestionProps) {
  const edits = useEdits();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const towns = trip.stops.map(([town]) => townName(town));
  const more = towns.length - MOST_STOPS;
  const route =
    more > 0 ? t("{names} and {more} more", { names: towns.slice(0, MOST_STOPS).join(", "), more }) : enumerate(towns);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await action();
    } catch (error) {
      setProblem(errorText(error));
      setBusy(false);
    }
  }

  return (
    <form
      class="trip"
      onSubmit={(event) => {
        event.preventDefault();
        const name = String(new FormData(event.currentTarget).get("name")).trim();
        void run(() => onSave(name));
      }}
    >
      <div class="covers">
        {trip.covers.map((photo) => (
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
      <p>
        {period(trip.first, trip.last)}
        <small class="dim">
          {[route, count(trip.photos, t("item"), t("items")), area].filter(Boolean).join(" · ")}
        </small>
      </p>
      <label>
        {t("Name of the album")}
        <input name="name" defaultValue={albumName(trip)} maxLength={100} autocomplete="off" required />
      </label>
      {problem && (
        <p role="alert" class="warning">
          {problem}
        </p>
      )}
      <p class="actions">
        <button type="submit" disabled={busy}>
          {t("Save as album")}
        </button>
        <button type="button" disabled={busy} onClick={() => void run(onRefuse)}>
          {t("Do not suggest")}
        </button>
      </p>
    </form>
  );
}
