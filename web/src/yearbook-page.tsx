import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { ApiError, type Overview, UNDATED, type Yearbook, api } from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText, photoDate } from "./format";
import { t } from "./i18n";
import { PageHeader } from "./page-header";
import { DeliverButtons } from "./share-dialog";
import { useTiles } from "./tiles-hook";
import { FORMATS, type Format, type Picks, chapterDates, chapterName, chosenIn, loadPicks, pagesOf, savePicks } from "./yearbook";
import { makeBook } from "./yearbook-file";

export const YEARBOOK = "#yearbook";

const SIZES: [photos: number, name: string][] = [
  [40, t("Short")],
  [80, t("Medium")],
  [150, t("Long")],
];
const FORMAT_NAMES: Record<Format, string> = { landscape: t("A4 landscape"), square: t("Square, 21 cm") };

interface Props {
  overview: Overview;
  onError: (error: unknown) => void;
}

/** The best photos of a year, as a suggestion that somebody changes and saves as a PDF */
export function YearbookPage({ overview, onError }: Props) {
  const edits = useEdits();
  const run = overview.run?.id;
  const years = yearsIn(overview);
  const [year, setYear] = useState(() => lastWhole(years));
  const [area, setArea] = useState("");
  const [size, setSize] = useState(80);
  const [format, setFormat] = useState<Format>("landscape");
  const [found, setFound] = useState<Yearbook | null>(null);
  const [picks, setPicks] = useState<Picks>(() => loadPicks(year, area));
  const [problem, setProblem] = useState("");
  /** Number of finished photos, or the file */
  const [book, setBook] = useState<number | File | null>(null);
  const making = useRef<AbortController | null>(null);
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    if (run === undefined || !year) return;
    const controller = new AbortController();
    setFound(null);
    setProblem("");
    setPicks(loadPicks(year, area));
    api.yearbook(year, size, area, controller.signal).then(setFound, (error) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onError(error);
      else setProblem(errorText(error));
    });
    return () => controller.abort();
  }, [run, year, size, area, onError]);

  const title = picks.title ?? t("Our year {year}", { year });
  // A finished file no longer fits after a change.
  useEffect(() => {
    return () => {
      making.current?.abort();
      making.current = null;
      setBook(null);
    };
  }, [found, picks, format]);

  const change = (next: Picks) => {
    setPicks(next);
    savePicks(year, area, next);
  };
  const chapters = (found?.chapters ?? []).map((chapter) => ({ chapter, photos: chosenIn(chapter, picks) }));
  const photos = chapters.reduce((sum, { photos }) => sum + photos.length, 0);
  const pages = 1 + chapters.reduce((sum, { photos }) => sum + pagesOf(photos).length, 0);
  const tiles = useTiles(found?.run, (found?.chapters ?? []).flatMap(({ photos }) => photos.map(([id]) => id)));

  async function make() {
    const controller = new AbortController();
    making.current = controller;
    setBook(0);
    setProblem("");
    try {
      const file = await makeBook({
        title,
        format,
        chapters,
        rotationOf: (photo) => edits.get(photo).rotation,
        onProgress: (done) => !controller.signal.aborted && setBook(done),
        signal: controller.signal,
      });
      if (!controller.signal.aborted) setBook(file);
    } catch (error) {
      if (controller.signal.aborted) return;
      setBook(null);
      setProblem(errorText(error));
    }
  }

  return (
    <main class="photos yearbook" aria-busy={run !== undefined && !found && !problem}>
      <PageHeader title={t("Review of the year")} back={["#collections", t("Collections")]} />
      <p class="dim">
        {t("Picstead suggests the best photos of a year. Favorites come first. Tap photos to take them out or add them, and save the result as a PDF.")}
      </p>
      <div class="filters">
        <select aria-label={t("Year")} value={year} onChange={(event) => setYear(event.currentTarget.value)}>
          {years.map((year) => <option key={year}>{year}</option>)}
        </select>
        {overview.areas.length > 1 && (
          <select aria-label={t("Area")} value={area} onChange={(event) => setArea(event.currentTarget.value)}>
            <option value="">{t("All areas")}</option>
            {overview.areas.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
          </select>
        )}
        <select aria-label={t("Length")} value={size} onChange={(event) => setSize(Number(event.currentTarget.value))}>
          {SIZES.map(([photos, name]) => <option key={photos} value={photos}>{name}</option>)}
        </select>
        <select
          aria-label={t("Pages")}
          value={format}
          onChange={(event) => setFormat(event.currentTarget.value as Format)}
        >
          {(Object.keys(FORMATS) as Format[]).map((format) => (
            <option key={format} value={format}>{FORMAT_NAMES[format]}</option>
          ))}
        </select>
      </div>
      <label>
        {t("Title")}
        <input
          value={title}
          maxLength={80}
          onInput={(event) => change({ ...picks, title: event.currentTarget.value })}
        />
      </label>
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (found && !chapters.length && t("There are no suitable photos of this year."))}
      </p>
      {chapters.map(({ chapter, photos }, number) => {
        const chosen = new Set(photos.map(([id]) => id));
        return (
          <section key={number}>
            <h2>
              {chapterName(chapter)} <small class="dim">{chapterDates(chapter)}</small>
            </h2>
            <ul class="picks">
              {chapter.photos.map((photo) => {
                const [id] = photo;
                const url = tiles.get(id);
                return (
                  <li key={id}>
                    <button
                      type="button"
                      aria-pressed={chosen.has(id)}
                      aria-label={photoDate(photo)}
                      onClick={() => change({ ...picks, photos: { ...picks.photos, [id]: !chosen.has(id) } })}
                    >
                      {url && <img src={url} alt="" style={{ transform: `rotate(${edits.get(id).rotation}deg)` }} />}
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      {photos > 0 && (
        <div class="finish">
          <span role="status">
            {typeof book === "number"
              ? t("{done} of {count} photos …", { done: book, count: photos })
              : `${count(photos, t("photo"), t("photos"))}, ${count(pages, t("page"), t("pages"))}`}
          </span>
          {book instanceof File ? (
            <DeliverButtons files={[book]} onProblem={setProblem} />
          ) : (
            <button type="button" class="primary" disabled={book !== null} onClick={() => void make()}>
              {t("Create PDF")}
            </button>
          )}
        </div>
      )}
    </main>
  );
}

export function yearsIn({ months }: Pick<Overview, "months">): string[] {
  const years = months.filter(([month]) => month !== UNDATED).map(([month]) => month.slice(0, 4));
  return [...new Set(years)].sort().reverse();
}

/** A year that is not over is rarely what somebody wants to look back on. */
function lastWhole(years: string[]): string {
  const now = String(new Date().getFullYear());
  return years.find((year) => year < now) ?? years[0] ?? "";
}
