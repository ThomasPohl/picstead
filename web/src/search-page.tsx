import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { ApiError, type Overview, type SearchResult, api } from "./api";
import { count, errorText, number } from "./format";
import { useLibrary } from "./library-hook";
import { arrange, queryOf, searchAddress } from "./search";
import { Timeline } from "./timeline";

/** Waits for a pause while typing. */
const TYPING_DELAY = 250;

interface Props {
  overview: Overview;
  onOutdated: () => Promise<void>;
  onError: (error: unknown) => void;
}

export function Search({ overview, onOutdated, onError }: Props) {
  const [query, setQuery] = useState(() => queryOf(location.hash) ?? "");
  const [found, setFound] = useState<{ query: string; result: SearchResult } | null>(null);
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const wanted = query.trim();
  const run = overview.run?.id;

  // Typing opens the keyboard, but only where the page does not show results already.
  useEffect(() => {
    if (!input.current?.value) input.current?.focus();
  }, []);

  useEffect(() => {
    history.replaceState(history.state, "", searchAddress(wanted));
    setProblem("");
    if (!wanted || run === undefined) {
      setFound(null);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await api.search(wanted, controller.signal);
        if (!controller.signal.aborted) setFound({ query: wanted, result });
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
  }, [wanted, run, onError]);

  return (
    <main class="photos search">
      <header>
        <h1>Suche</h1>
        <a class="button" href="#">
          Fotos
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
          aria-label="Ort, Datum oder Ereignis"
          placeholder="Ort, Datum oder Ereignis"
          autocomplete="off"
          maxLength={100}
          value={query}
          onInput={(event) => setQuery(event.currentTarget.value)}
        />
      </form>
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (found && wanted ? summary(found.result) : "")}
      </p>
      {!wanted && <Suggestions overview={overview} onPick={setQuery} onError={onError} />}
      {wanted && found && found.result.photos.length > 0 && (
        <Results
          key={`${found.result.run}/${found.query}`}
          result={found.result}
          onOutdated={onOutdated}
          onError={onError}
        />
      )}
    </main>
  );
}

function summary({ total, photos }: SearchResult): string {
  if (!total) return "Nichts gefunden. Versuche es mit weniger Wörtern.";
  const all = count(total, "Treffer", "Treffer");
  if (total === photos.length) return all;
  return `${all}. Die neuesten ${number.format(photos.length)} sind zu sehen.`;
}

interface ResultsProps extends Omit<Props, "overview"> {
  result: SearchResult;
}

function Results({ result, onOutdated, onError }: ResultsProps) {
  const position = useRef(0);
  const { months, source } = useMemo(() => arrange(result), [result]);
  const library = useLibrary(result.run, source, onOutdated, onError);
  return (
    library && (
      <Timeline months={months} library={library} position={position} onProblem={onOutdated} />
    )
  );
}

interface SuggestionsProps extends Pick<Props, "overview" | "onError"> {
  onPick: (query: string) => void;
}

function Suggestions({ overview, onPick, onError }: SuggestionsProps) {
  const [places, setPlaces] = useState<string[] | null>(null);
  const run = overview.run?.id;
  useEffect(() => {
    api.places().then(setPlaces, (error) => {
      if (error instanceof ApiError && error.status === 401) onError(error);
      else setPlaces([]); // the page also works without them
    });
  }, [run, onError]);
  if (!places) return null; // the years would move when the towns arrive
  const years = [...new Set(overview.months.map(([month]) => month.slice(0, 4)))];
  return (
    <>
      <Chips title="Sammlungen" names={["Favoriten"]} onPick={onPick} />
      <Chips title="Orte" names={places} onPick={onPick} />
      <Chips title="Jahre" names={years} onPick={onPick} />
      <p class="dim">
        Die Suche versteht zum Beispiel „August 2027“, „24.12.“, „Winter“ und Ordnernamen. Wörter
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
