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
import { EMPTY, arrange, criteriaOf, parameters, searchAddress } from "./search";
import { AlbumTools } from "./selection";
import { AccountLink, PageHeader } from "./page-header";
import { PEOPLE, PersonTools } from "./people-page";
import { period } from "./trip-names";
import { ShareLinkButton } from "./share-link";
import { Timeline } from "./timeline";
import { t } from "./i18n";
import { contentName, townName } from "./names";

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
    ? t("Search in this album")
    : criteria.person
      ? t("Search in these photos")
      : t("Place, date or event");

  // Typing opens the keyboard, but only where the page does not show results already.
  useEffect(() => {
    if (!wanted) input.current?.focus();
  }, []);

  // The navigation leads here as well, and starts anew. The page itself changes the address silently.
  useEffect(() => {
    const update = () => setCriteria((old) => criteriaOf(location.hash) ?? old);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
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
      <PageHeader
        title={criteria.album ? (album?.name ?? t("Album")) : criteria.person || t("Search")}
        {...(criteria.album
          ? { back: [ALBUMS, t("Albums")] }
          : criteria.person
            ? { back: [PEOPLE, t("People")] }
            : {})}
      >
        {!criteria.album && !criteria.person && <AccountLink user={overview.user} />}
      </PageHeader>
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
          <span>{t("Only photos from the map section")}</span>
          <button type="button" onClick={() => change({ box: "" })}>
            {t("Clear")}
          </button>
        </p>
      )}
      {criteria.first && criteria.last && (
        <p class="part">
          <span>{period(criteria.first, criteria.last)}</span>
          <button type="button" onClick={() => change({ first: "", last: "" })}>
            {t("Clear")}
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
      {album && overview.sharing && <ShareLinkButton key={`link-${album.id}`} album={album} />}
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (found && wanted ? summary(found.result, wanted === `album=${criteria.album}`) : "")}
      </p>
      {!wanted && suggestions && (
        <Suggestions
          overview={overview}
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
    return total ? count(total, t("item"), t("items")) : t("This album is empty or deleted.");
  }
  if (!total) return t("Nothing found. Try fewer words or filters.");
  const all = count(total, t("result"), t("results"));
  if (total === photos.length) return all;
  return t("{all}. The latest {count} are shown.", { all, count: number.format(photos.length) });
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
          label={t("Area")}
          value={criteria.area}
          options={overview.areas.map(({ id, name }) => [id, name])}
          onChange={(area) => onChange({ area })}
        />
      )}
      <Select
        label={t("Camera")}
        value={camera}
        options={listed(camera, cameras).map((name) => [name, name])}
        onChange={(camera) => onChange({ camera })}
      />
      {(tag || tags.length > 0) && (
        <Select
          label={t("Tag")}
          value={tag}
          options={listed(tag, tags).map((name) => [name, name])}
          onChange={(tag) => onChange({ tag })}
        />
      )}
      {(by || photographers.length > 0) && (
        <Select
          label={t("Taken by")}
          value={by}
          options={listed(by, photographers).map((name) => [name, name])}
          onChange={(by) => onChange({ by })}
        />
      )}
      <Select
        label={t("Type")}
        value={criteria.media}
        options={[
          ["image", t("Photos only")],
          ["video", t("Videos only")],
        ]}
        onChange={(media) => onChange({ media })}
      />
      <Select
        label={t("Details")}
        value={criteria.unknown}
        options={[
          ["place", t("Without place")],
          ["guess", t("Place estimated")],
          ["date", t("Without date")],
          ["conflict", t("Date in conflict")],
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
  contents: string[];
  places: string[];
  tags: string[];
  people: string[];
  onTag: (tag: string) => void;
  onPerson: (name: string) => void;
  onPick: (query: string) => void;
  onUnknown: (unknown: Criteria["unknown"]) => void;
}

function Suggestions({ overview, contents, places, tags, people, onTag, onPerson, onPick, onUnknown }: SuggestionsProps) {
  const months = overview.months.map(([month]) => month);
  const dated = months.filter((month) => month !== UNDATED);
  const years = [...new Set(dated.map((month) => month.slice(0, 4)))];
  const undated = dated.length < months.length;
  return (
    <>
      <Chips
        title={t("Collections")}
        names={[t("Favorites"), ...(undated ? [t("Without date")] : []), t("Date in conflict")]}
        onPick={(name) => {
          if (name === t("Favorites")) onPick(name);
          else onUnknown(name === t("Without date") ? "date" : "conflict");
        }}
      />
      {overview.faces && (
        <section class="chips">
          <h2>{t("People")}</h2>
          {people.slice(0, 12).map((name) => (
            <button key={name} type="button" onClick={() => onPerson(name)}>
              {name}
            </button>
          ))}
          <a class="button" href={PEOPLE}>
            {t("All people")}
          </a>
        </section>
      )}
      <Chips title={t("Tags")} names={tags} onPick={onTag} />
      <Chips title={t("Visible")} names={contents.map(contentName)} onPick={onPick} />
      <Chips title={t("Places")} names={places.map(townName)} onPick={onPick} />
      <Chips title={t("Years")} names={years} onPick={onPick} />
      <p class="dim">
        {t("The search understands, for example, “August 2027”, “24 December”, “winter”, folder names, tags and people. Words can be combined.")}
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
