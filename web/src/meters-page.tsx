import { createPortal } from "preact/compat";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "preact/hooks";
import {
  ApiError,
  type MeterEntry,
  type MeterKind,
  type MeterSeries,
  type Meters,
  type Photo,
  type PhotoReading,
  type Reading,
  UNDATED,
  api,
  previewUrl,
} from "./api";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { errorText, localDate, takenAt } from "./format";
import { KINDS, REGISTERS, UNITS, type Use, amount, editable, parseAmount, rate, seriesName, table, uses } from "./meters";
import { useNotify } from "./notify";
import { Dialog } from "./selection";
import { stackAddress } from "./stack-page";
import { useTiles } from "./tiles-hook";

export const METERS = "#zaehler";
const FIRST = 6;
/** Opening a photo and coming back should not start at the top again. */
let position = 0;

/** Saves what a photo shows and offers to take it back. Resolves to whether it worked. */
export function useMeterChange() {
  const edits = useEdits();
  const notify = useNotify();
  return async (photo: Photo, entry: MeterEntry | null, refresh: () => void): Promise<boolean> => {
    const failed = (error: unknown) => notify({ text: errorText(error) });
    try {
      const undo = await edits.changeMeter(photo[0], entry);
      notify({
        text: entry
          ? `${seriesName(entry)}: ${amount(entry.value, entry.kind)} gespeichert.`
          : "Das Bild zählt nicht mehr als Zähler.",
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
  /** Changes with every new index */
  state: string | undefined;
  onChanged: () => Promise<void>;
  onError: (error: unknown) => void;
}

/** What electricity, gas and water meters showed in photos */
export function MetersPage({ state, onChanged, onError }: Props) {
  const notify = useNotify();
  const change = useMeterChange();
  const [found, setFound] = useState<Meters | null>(null);
  const [problem, setProblem] = useState("");
  const [editing, setEditing] = useState<PhotoReading | null>(null);

  const load = useCallback(
    () =>
      api.meters().then(
        (loaded) => {
          setFound(loaded);
          setProblem("");
        },
        (error) => {
          if (error instanceof ApiError && error.status === 401) onError(error);
          else setProblem(errorText(error));
        },
      ),
    [onError],
  );
  useEffect(() => {
    if (state !== undefined) void load();
  }, [state, load]);

  const loaded = found !== null;
  useEffect(() => {
    window.scrollTo(0, loaded ? position : 0);
    if (loaded) position = 0;
  }, [loaded]);

  const { series = [], unread = [] } = found ?? {};
  const tiles = useTiles(
    found?.run,
    [...unread, ...series.flatMap(({ readings }) => readings.slice().reverse())].map(
      ({ photo }) => photo[0],
    ),
  );

  async function hide(hidden: boolean) {
    try {
      await api.hideTheme({ id: randomId(), theme: "meters", hidden });
      await load();
      await onChanged();
    } catch (error) {
      notify({ text: errorText(error) });
    }
  }

  return (
    <main class="photos meters" aria-busy={state !== undefined && !found && !problem}>
      <header>
        <h1>Zähler</h1>
        <a class="button" href="#suche">
          Suche
        </a>
      </header>
      {problem && (
        <p role="status" class="warning">
          {problem}
        </p>
      )}
      {found && !series.length && !unread.length && (
        <p class="dim">
          {found.enabled
            ? "Noch keine Bilder von Zählern. Der nächtliche Lauf erkennt sie und liest sie ab."
            : "Noch keine Zählerstände. Der nächtliche Lauf liest sie ab, sobald [meters] in der Konfiguration eingeschaltet ist."}
        </p>
      )}
      {unread.length > 0 && (
        <section>
          <h2>Noch zu klären</h2>
          <p class="dim">Hier fehlt noch eine Angabe. Danach zählen diese Bilder im Verlauf mit.</p>
          <Readings
            readings={unread}
            tiles={tiles}
            describe={({ photo, kind, value, register, sure }) => [
              kind ? seriesName({ kind, register }) : "Art unbekannt",
              kind && value ? `${sure ? "" : "Vielleicht "}${amount(value, kind)}` : "",
              photo[1] === UNDATED
                ? "Das Datum fehlt. Im Bild unter „Alle Angaben“ lässt es sich festlegen."
                : value && kind === "power"
                  ? "Bitte das Zählwerk bestätigen."
                  : "",
            ]}
            action="Eintragen"
            onEdit={setEditing}
          />
        </section>
      )}
      {series.map((one) => (
        <Series
          key={`${one.kind}/${one.meter}/${one.register}`}
          series={one}
          tiles={tiles}
          onEdit={setEditing}
        />
      ))}
      {found && (series.length > 0 || unread.length > 0) && (
        <section>
          <label class="check">
            <input
              type="checkbox"
              checked={found.hidden}
              onChange={(event) => void hide(event.currentTarget.checked)}
            />
            Bilder mit Zählerstand in meiner Zeitachse ausblenden
          </label>
          {series.length > 0 && (
            <p>
              <button type="button" onClick={() => save(table(series))}>
                Als Tabelle herunterladen
              </button>
            </p>
          )}
        </section>
      )}
      {editing && (
        <MeterDialog
          photo={editing.photo}
          reading={editing}
          known={series}
          onEntry={async (entry) => {
            if (await change(editing.photo, entry, () => void load())) setEditing(null);
          }}
          onClose={() => setEditing(null)}
        />
      )}
    </main>
  );
}

function save(text: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  link.download = `Zählerstände ${localDate()}.csv`;
  link.click();
  // Safari still needs the address for a moment.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

interface SeriesProps {
  series: MeterSeries;
  tiles: Map<string, string>;
  onEdit: (reading: PhotoReading) => void;
}

function Series({ series, tiles, onEdit }: SeriesProps) {
  const [all, setAll] = useState(false);
  const { kind, meter, readings } = series;
  const used = useMemo(() => uses(series), [series]);
  const byPhoto = new Map(used.map((use) => [readings[use.index]?.photo[0], use]));
  const latest = readings.filter(({ fits }) => fits).at(-1);
  const newest = readings.slice().reverse();
  return (
    <section>
      <h2>{seriesName(series)}</h2>
      {meter && <p class="dim">Zähler {meter}</p>}
      {latest && (
        <p class="latest">
          <b>{amount(latest.value, kind)}</b>
          <small class="dim">{takenAt(latest.photo[1])}</small>
        </p>
      )}
      {used.length > 1 && <Chart uses={used} kind={kind} name={seriesName(series)} />}
      <Readings
        readings={all ? newest : newest.slice(0, FIRST)}
        tiles={tiles}
        describe={(reading) => {
          const use = byPhoto.get(reading.photo[0]);
          return [
            amount(reading.value, kind),
            use ? `+${amount(use.amount, kind, decimals(reading.value))}, ${rate(use.perDay, kind)} pro Tag` : "",
            !reading.fits
              ? "Passt nicht zu den anderen Ständen. Bitte prüfen."
              : !reading.sure
                ? "Nicht sicher gelesen. Bitte prüfen."
                : "",
          ];
        }}
        action="Ändern"
        onEdit={onEdit}
      />
      {!all && readings.length > FIRST && (
        <p>
          <button type="button" onClick={() => setAll(true)}>
            Alle {readings.length} Stände zeigen
          </button>
        </p>
      )}
    </section>
  );
}

function decimals(value: string): number {
  return value.split(".")[1]?.length ?? 0;
}

interface ReadingsProps<T extends PhotoReading> {
  readings: T[];
  tiles: Map<string, string>;
  /** Main text, more about it, and a warning */
  describe: (reading: T) => (string | undefined)[];
  action: string;
  onEdit: (reading: T) => void;
}

function Readings<T extends PhotoReading>({ readings, tiles, describe, action, onEdit }: ReadingsProps<T>) {
  const edits = useEdits();
  return (
    <ul>
      {readings.map((reading) => {
        const [id, taken] = reading.photo;
        const [main, more, warning] = describe(reading);
        return (
          <li key={id}>
            <a
              href={stackAddress(id)}
              aria-label={`Bild vom ${takenAt(taken)} zeigen`}
              onClick={() => {
                position = window.scrollY;
              }}
            >
              {tiles.get(id) && (
                <img
                  src={tiles.get(id)}
                  alt=""
                  style={{ transform: `rotate(${edits.get(id).rotation}deg)` }}
                />
              )}
            </a>
            <span>
              {main}
              <small class="dim">{takenAt(taken)}</small>
              {more && <small class="dim">{more}</small>}
              {warning && <small class="warning">{warning}</small>}
            </span>
            <button type="button" onClick={() => onEdit(reading)}>
              {action}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

const WIDTH = 480;
const HEIGHT = 120;
const GAP = 2;
const LEAST = 3;

/** Use per day between readings. The wider a bar, the longer the time. */
function Chart({ uses, kind, name }: { uses: Use[]; kind: MeterKind; name: string }) {
  const [chosen, setChosen] = useState<number | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const first = uses[0]?.from ?? 0;
  const last = uses.at(-1)?.to ?? 1;
  const most = Math.max(...uses.map(({ perDay }) => perDay)) || 1;
  const x = (time: number) => ((time - first) / (last - first)) * WIDTH;
  const shown = uses[chosen ?? uses.length - 1];

  function choose(event: PointerEvent) {
    const box = svg.current?.getBoundingClientRect();
    if (!box) return;
    const at = ((event.clientX - box.left) / box.width) * WIDTH;
    const index = uses.findIndex(({ to }) => at <= x(to));
    setChosen(index < 0 ? uses.length - 1 : index);
  }

  function step(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    setChosen((old) => Math.min(uses.length - 1, Math.max(0, (old ?? uses.length - 1) + move)));
  }

  return (
    <figure>
      <figcaption aria-live="polite">
        {shown && (
          <>
            <b>{rate(shown.perDay, kind)} pro Tag</b>
            <small class="dim">
              {day(shown.from)} bis {day(shown.to)}
            </small>
          </>
        )}
      </figcaption>
      <svg
        ref={svg}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
        role="img"
        tabIndex={0}
        aria-label={`${name}: Verbrauch pro Tag, höchstens ${rate(most, kind)}. Mit den Pfeiltasten durch die Zeiträume.`}
        onPointerDown={choose}
        onPointerMove={choose}
        onPointerLeave={(event) => event.pointerType === "mouse" && setChosen(null)}
        onKeyDown={step}
      >
        {uses.map(({ from, to, perDay }, index) => {
          const width = Math.max(1, x(to) - x(from) - GAP);
          const height = Math.max(LEAST, (perDay / most) * HEIGHT);
          return (
            <rect
              key={from}
              x={x(from)}
              y={HEIGHT - height}
              width={width}
              height={height}
              class={chosen === null || chosen === index ? "" : "other"}
            />
          );
        })}
      </svg>
      <p class="dim axis">
        <span>{day(first)}</span>
        <span>{day(last)}</span>
      </p>
    </figure>
  );
}

function day(time: number): string {
  return new Date(time).toLocaleDateString("de-DE", { dateStyle: "medium" });
}

interface DialogProps {
  photo: Photo;
  reading: Reading | null;
  /** Meters to choose from */
  known: MeterSeries[];
  onEntry: (entry: MeterEntry | null) => Promise<void>;
  onClose: () => void;
}

/** Shows the photo and asks for the number in it */
export function MeterDialog({ photo, reading, known, onEntry, onClose }: DialogProps) {
  const edits = useEdits();
  const list = useId();
  const [kind, setKind] = useState<MeterKind | "">(reading?.kind ?? "");
  const [register, setRegister] = useState(reading?.register ?? "");
  const [value, setValue] = useState(editable(reading?.value ?? null));
  const [meter, setMeter] = useState(reading?.meter ?? "");
  const [busy, setBusy] = useState(false);
  const number = parseAmount(value);
  const serial = meter.replace(/[\s.-]/g, "").toUpperCase();
  const valid = /^[0-9A-Z]{0,20}$/.test(serial);
  const meters = [...new Set(known.filter((one) => one.kind === kind && one.meter).map((one) => one.meter))];

  async function save(entry: MeterEntry | null) {
    setBusy(true);
    await onEntry(entry);
    setBusy(false);
  }

  return createPortal(
    <Dialog title="Zählerstand" onClose={onClose}>
      <a class="shown" href={previewUrl(photo)} target="_blank" rel="noreferrer">
        <img
          src={previewUrl(photo)}
          alt="Bild des Zählers, öffnet sich groß"
          style={{ transform: `rotate(${edits.get(photo[0]).rotation}deg)` }}
        />
      </a>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!kind || !number || !valid) return;
          void save({
            kind,
            value: number,
            register: kind === "power" ? register || null : null,
            meter: serial || null,
          });
        }}
      >
        <label>
          Art
          <select value={kind} onChange={(event) => setKind(event.currentTarget.value as MeterKind | "")}>
            <option value="">Bitte wählen</option>
            {Object.entries(KINDS).map(([name, text]) => (
              <option key={name} value={name}>
                {text}
              </option>
            ))}
          </select>
        </label>
        {kind === "power" && (
          <label>
            Zählwerk
            <select value={register} onChange={(event) => setRegister(event.currentTarget.value)}>
              <option value="">Nur eines</option>
              {Object.entries(REGISTERS).map(([code, text]) => (
                <option key={code} value={code}>
                  {text} ({code})
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Stand{kind && ` in ${UNITS[kind]}`}
          <input
            inputMode="decimal"
            autocomplete="off"
            maxLength={20}
            value={value}
            onInput={(event) => setValue(event.currentTarget.value)}
          />
        </label>
        <p class="dim">
          {number && kind
            ? `Gespeichert wird ${amount(number, kind)}.`
            : "Die Nachkommastellen nach einem Komma, zum Beispiel 24315,80."}
        </p>
        <label>
          Zählernummer, falls bekannt
          <input
            autocomplete="off"
            maxLength={30}
            list={list}
            value={meter}
            onInput={(event) => setMeter(event.currentTarget.value)}
          />
        </label>
        <datalist id={list}>
          {meters.map((name) => name && <option key={name} value={name} />)}
        </datalist>
        <button type="submit" class="primary" disabled={busy || !kind || !number || !valid}>
          Speichern
        </button>
      </form>
      {reading && (
        <p class="choices">
          <button type="button" disabled={busy} onClick={() => void save(null)}>
            Das ist kein Zähler
          </button>
        </p>
      )}
    </Dialog>,
    document.body,
  );
}
