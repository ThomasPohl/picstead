import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { ALBUMS } from "./albums-page";
import {
  type Album,
  ApiError,
  type Criteria,
  type Overview,
  type SearchResult,
  UNDATED,
  api,
} from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText, number } from "./format";
import { useLibrary } from "./library-hook";
import { mapAddress } from "./map-page";
import { EMPTY, arrange, criteriaOf, parameters, searchAddress } from "./search";
import { AlbumTools } from "./selection";
import { CAMERAS } from "./cameras-page";
import { METERS } from "./meters-page";
import { PEOPLE, PersonTools } from "./people-page";
import { period } from "./trip-names";
import { Timeline } from "./timeline";

/** Waits for a pause while typing. */
const TYPING_DELAY = 250;

interface Found {
  wanted: string;
  result: SearchResult & { album?: Album | null };
}

interface Props {
  overview: Overview;
  onOutdated: () => Promise<void>;
  onError: (error: unknown) => void;
}

export function Search({ overview, onOutdated, onError }: Props) {
  const [criteria, setCriteria] = useState(() => criteriaOf(location.hash) ?? EMPTY);
  const change = (values: Partial<Criteria>) => setCriteria((old) => ({ ...old, ...values }));
  const [found, setFound] = useState<Found | null>(null);
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const wanted = parameters(criteria);
  const { collectionVersion } = useEdits();
  const suggestions = useSuggestions(`${overview.run?.id}/${collectionVersion}`, onError);
  const run = overview.run?.id;
  const album = found?.result.album;
  const hint = criteria.album
    ? "In diesem Album suchen"
    : criteria.person
      ? "In diesen Bildern suchen"
      : "Ort, Datum oder Ereignis";

  // Typing opens the keyboard, but only where the page does not show results already.
  useEffect(() => {
    if (!wanted) input.current?.focus();
  }, []);

  useEffect(() => {
    history.replaceState(history.state, "", wanted ? `${searchAddress()}?${wanted}` : searchAddress());
    setProblem("");
    if (!wanted || run === undefined) {
      setFound(null);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await api.search(wanted, controller.signal);
        if (!controller.signal.aborted) setFound({ wanted, result });
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      }
    }, TYPING_DELAY);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [wanted, run, collectionVersion, onError]);

  return (
    <main class="photos search">
      <header>
        <h1>{criteria.album ? (album?.name ?? "Album") : criteria.person || "Suche"}</h1>
        <a class="button" href={criteria.album ? ALBUMS : "#"}>
          {criteria.album ? "Alben" : "Fotos"}
        </a>
      </header>
      <form
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          input.current?.blur(); // hides the keyboard
        }}
      >
        <input
          ref={input}
          type="search"
          enterkeyhint="search"
          aria-label={hint}
          placeholder={hint}
          autocomplete="off"
          maxLength={100}
          value={criteria.q}
          onInput={(event) => change({ q: event.currentTarget.value })}
        />
        {!criteria.album && (
          <Filters
            criteria={criteria}
            overview={overview}
            cameras={suggestions?.cameras ?? []}
            tags={suggestions?.tags ?? []}
            photographers={suggestions?.photographers ?? []}
            onChange={change}
          />
        )}
      </form>
      {criteria.box && (
        <p class="part">
          <span>Nur Bilder aus dem Kartenausschnitt</span>
          <button type="button" onClick={() => change({ box: "" })}>
            Aufheben
          </button>
        </p>
      )}
      {criteria.first && criteria.last && (
        <p class="part">
          <span>{period(criteria.first, criteria.last)}</span>
          <button type="button" onClick={() => change({ first: "", last: "" })}>
            Aufheben
          </button>
        </p>
      )}
      {criteria.person && <PersonTools name={criteria.person} />}
      {album?.own && (
        <AlbumTools
          key={album.id}
          album={album}
          onDeleted={() => location.replace(ALBUMS)}
        />
      )}
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (found && wanted ? summary(found.result, wanted === `album=${criteria.album}`) : "")}
      </p>
      {!wanted && suggestions && (
        <Suggestions
          overview={overview}
          cameras={suggestions.cameras}
          contents={suggestions.contents}
          places={suggestions.places}
          tags={suggestions.tags}
          onTag={(tag) => change({ tag })}
          people={suggestions.people}
          onPerson={(person) => location.assign(searchAddress({ ...EMPTY, person }))}
          onPick={(q) => change({ q })}
          onUnknown={(unknown) => change({ unknown })}
        />
      )}
      {wanted && found && found.result.photos.length > 0 && (
        <Results
          key={`${found.result.run}/${found.wanted}`}
          result={found.result}
          tag={new URLSearchParams(found.wanted).get("tag") ?? undefined}
          person={new URLSearchParams(found.wanted).get("person") ?? undefined}
          onOutdated={onOutdated}
          onError={onError}
        />
      )}
    </main>
  );
}

function summary({ total, photos }: SearchResult, wholeAlbum: boolean): string {
  if (wholeAlbum) {
    return total ? count(total, "Aufnahme", "Aufnahmen") : "Dieses Album ist leer oder gelöscht.";
  }
  if (!total) return "Nichts gefunden. Versuche es mit weniger Wörtern oder Filtern.";
  const all = count(total, "Treffer", "Treffer");
  if (total === photos.length) return all;
  return `${all}. Die neuesten ${number.format(photos.length)} sind zu sehen.`;
}

interface ResultsProps extends Omit<Props, "overview"> {
  result: Found["result"];
  tag: string | undefined;
  person: string | undefined;
}

function Results({ result, tag, person, onOutdated, onError }: ResultsProps) {
  const position = useRef(0);
  const { months, source } = useMemo(() => arrange(result), [result]);
  const library = useLibrary(result.run, source, onOutdated, onError);
  return (
    library && (
      <Timeline
        months={months}
        library={library}
        position={position}
        onProblem={onOutdated}
        album={result.album}
        tag={tag}
        person={person}
      />
    )
  );
}

interface FiltersProps {
  criteria: Criteria;
  overview: Overview;
  cameras: string[];
  tags: string[];
  photographers: string[];
  onChange: (values: Partial<Criteria>) => void;
}

function Filters({ criteria, overview, cameras, tags, photographers, onChange }: FiltersProps) {
  // A chosen entry stays in the list, even if it is rare or the list is not there yet.
  const { camera, tag, by } = criteria;
  const listed = (chosen: string, names: string[]) =>
    chosen && !names.includes(chosen) ? [chosen, ...names] : names;
  return (
    <div class="filters">
      {overview.areas.length > 1 && (
        <Select
          label="Bereich"
          value={criteria.area}
          options={overview.areas.map(({ id, name }) => [id, name])}
          onChange={(area) => onChange({ area })}
        />
      )}
      <Select
        label="Kamera"
        value={camera}
        options={listed(camera, cameras).map((name) => [name, name])}
        onChange={(camera) => onChange({ camera })}
      />
      {(tag || tags.length > 0) && (
        <Select
          label="Schlagwort"
          value={tag}
          options={listed(tag, tags).map((name) => [name, name])}
          onChange={(tag) => onChange({ tag })}
        />
      )}
      {(by || photographers.length > 0) && (
        <Select
          label="Fotografiert von"
          value={by}
          options={listed(by, photographers).map((name) => [name, name])}
          onChange={(by) => onChange({ by })}
        />
      )}
      <Select
        label="Art"
        value={criteria.media}
        options={[
          ["image", "Bilder"],
          ["video", "Videos"],
        ]}
        onChange={(media) => onChange({ media })}
      />
      <Select
        label="Angaben"
        value={criteria.unknown}
        options={[
          ["place", "Ohne Ort"],
          ["guess", "Ort geschätzt"],
          ["date", "Ohne Datum"],
          ["conflict", "Datum widersprüchlich"],
        ]}
        onChange={(unknown) => onChange({ unknown })}
      />
    </div>
  );
}

interface SelectProps<T extends string> {
  label: string;
  value: T | "";
  options: [value: T, name: string][];
  onChange: (value: T | "") => void;
}

/** The first entry names the filter and switches it off. */
function Select<T extends string>({ label, value, options, onChange }: SelectProps<T>) {
  return (
    <select
      aria-label={label}
      class={value ? "active" : ""}
      value={value}
      onChange={(event) => onChange(event.currentTarget.value as T | "")}
    >
      <option value="">{label}</option>
      {options.map(([key, name]) => (
        <option key={key} value={key}>
          {name}
        </option>
      ))}
    </select>
  );
}

interface SuggestionLists {
  places: string[];
  cameras: string[];
  tags: string[];
  people: string[];
  photographers: string[];
  contents: string[];
}

/** null while loading, so that nothing moves when the towns arrive */
function useSuggestions(state: string, onError: (error: unknown) => void) {
  const [lists, setLists] = useState<SuggestionLists | null>(null);
  useEffect(() => {
    api.suggestions().then(setLists, (error) => {
      if (error instanceof ApiError && error.status === 401) onError(error);
      // The page also works without them.
      else setLists({ places: [], cameras: [], tags: [], people: [], photographers: [], contents: [] });
    });
  }, [state, onError]);
  return lists;
}

interface SuggestionsProps {
  overview: Overview;
  cameras: string[];
  contents: string[];
  places: string[];
  tags: string[];
  people: string[];
  onTag: (tag: string) => void;
  onPerson: (name: string) => void;
  onPick: (query: string) => void;
  onUnknown: (unknown: Criteria["unknown"]) => void;
}

function Suggestions({ overview, cameras, contents, places, tags, people, onTag, onPerson, onPick, onUnknown }: SuggestionsProps) {
  const months = overview.months.map(([month]) => month);
  const dated = months.filter((month) => month !== UNDATED);
  const years = [...new Set(dated.map((month) => month.slice(0, 4)))];
  const undated = dated.length < months.length;
  return (
    <>
      <Chips
        title="Sammlungen"
        names={["Favoriten", ...(undated ? ["Ohne Datum"] : []), "Datum widersprüchlich"]}
        onPick={(name) => {
          if (name === "Favoriten") onPick(name);
          else onUnknown(name === "Ohne Datum" ? "date" : "conflict");
        }}
      />
      {overview.faces && (
        <section class="chips">
          <h2>Personen</h2>
          {people.slice(0, 12).map((name) => (
            <button key={name} type="button" onClick={() => onPerson(name)}>
              {name}
            </button>
          ))}
          <a class="button" href={PEOPLE}>
            Alle Personen
          </a>
        </section>
      )}
      <Chips title="Schlagwörter" names={tags} onPick={onTag} />
      <Chips title="Zu sehen" names={contents} onPick={onPick} />
      {places.length > 0 && (
        <section class="chips">
          <h2>Karte</h2>
          <a class="button" href={mapAddress()}>
            Auf der Karte zeigen
          </a>
        </section>
      )}
      {cameras.length > 0 && (
        <section class="chips">
          <h2>Kameras</h2>
          <a class="button" href={CAMERAS}>
            Wer hat fotografiert?
          </a>
        </section>
      )}
      {overview.meters && (
        <section class="chips">
          <h2>Zähler</h2>
          <a class="button" href={METERS}>
            Zählerstände
          </a>
        </section>
      )}
      <Chips title="Orte" names={places} onPick={onPick} />
      <Chips title="Jahre" names={years} onPick={onPick} />
      <p class="dim">
        Die Suche versteht zum Beispiel „August 2027“, „24.12.“, „Winter“, Ordnernamen, Schlagwörter und Personen. Wörter
        lassen sich kombinieren.
      </p>
    </>
  );
}

interface ChipsProps {
  title: string;
  names: string[];
  onPick: (name: string) => void;
}

function Chips({ title, names, onPick }: ChipsProps) {
  if (!names.length) return null;
  return (
    <section class="chips">
      <h2>{title}</h2>
      {names.map((name) => (
        <button key={name} type="button" onClick={() => onPick(name)}>
          {name}
        </button>
      ))}
    </section>
  );
}
