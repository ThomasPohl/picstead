import { createPortal } from "preact/compat";
import { useState } from "preact/hooks";
import { type Photo, type TakenSource, api } from "./api";
import { type DateParts, dateOf, minutesBetween, partsOf, shiftText } from "./dates";
import { useEdits } from "./edits-hook";
import { count, errorText, monthNames, takenAt } from "./format";
import { useNotify } from "./notify";
import { Dialog } from "./selection";
import { t } from "./i18n";

/** Sources that somebody may prefer for several photos at once, with their names */
const SOURCES: [source: TakenSource, name: string][] = [
  ["folder", t("From the folder name")],
  ["filename", t("From the file name")],
  ["exif", t("From the camera")],
  ["file", t("Modification date of the file")],
];
const DAYS = Array.from({ length: 31 }, (_, index) => String(index + 1));

export type DateChange =
  | { value: string }
  | { source: TakenSource }
  /** In minutes */
  | { shift: number }
  /** The file decides again. */
  | { reset: true };

/** Changes dates and offers to take that back. Resolves to whether it worked. */
export function useDateChange(onChanged: () => void) {
  const edits = useEdits();
  const notify = useNotify();
  return async (photos: Photo[], change: DateChange): Promise<boolean> => {
    try {
      const { changed, undo } = await edits.changeDates(await withStacks(photos), change);
      const back = () =>
        undo().then(onChanged, (error: unknown) => notify({ text: errorText(error) }));
      if (changed) {
        const what = count(changed, t("item"), t("items"));
        const text =
          "value" in change
            ? t("{what} with date {date}.", { what, date: takenAt(change.value) })
            : "shift" in change
              ? `${what}: ${shiftText(change.shift)}.`
              : t("Date of {what} changed.", { what });
        notify({ text, undo: () => void back() });
        onChanged();
      } else {
        notify({
          text:
            "shift" in change
              ? t("This gives no possible date for any of these items.")
              : t("There is no date there for these photos."),
        });
      }
      return changed > 0;
    } catch (error) {
      notify({ text: errorText(error) });
      return false;
    }
  };
}

interface Props {
  photos: Photo[];
  /** Whether to offer the sources. For a single photo, its details already list them. */
  sources: boolean;
  onChange: (change: DateChange) => Promise<void>;
  onClose: () => void;
}

export function DateDialog({ photos, sources, onChange, onClose }: Props) {
  const [parts, setParts] = useState(() => common(photos));
  const [busy, setBusy] = useState(false);
  const value = dateOf(parts);
  const set = (change: Partial<DateParts>) => setParts((old) => ({ ...old, ...change }));

  async function save(change: DateChange) {
    setBusy(true);
    await onChange(change);
    setBusy(false);
  }

  return createPortal(
    <Dialog title={t("Set date")} onClose={onClose}>
      <form
        class="date"
        onSubmit={(event) => {
          event.preventDefault();
          if (value) void save({ value });
        }}
      >
        <label>
          {t("Year")}
          <input
            inputMode="numeric"
            autocomplete="off"
            maxLength={4}
            placeholder={t("e.g. 1998")}
            value={parts.year}
            onInput={(event) => set({ year: event.currentTarget.value })}
          />
        </label>
        <label>
          {t("Month")}
          <select value={parts.month} onChange={(event) => set({ month: event.currentTarget.value })}>
            <option value="">{t("unknown")}</option>
            {monthNames().map((name, index) => (
              <option key={name} value={String(index + 1)}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("Day")}
          <select
            value={parts.month && parts.day}
            disabled={!parts.month}
            onChange={(event) => set({ day: event.currentTarget.value })}
          >
            <option value="">{t("unknown")}</option>
            {DAYS.map((day) => (
              <option key={day}>{day}</option>
            ))}
          </select>
        </label>
        <label>
          {t("Time")}
          <input
            type="time"
            value={parts.month && parts.day && parts.time}
            disabled={!parts.month || !parts.day}
            onInput={(event) => set({ time: event.currentTarget.value })}
          />
        </label>
        <p class="dim">
          {t("Only the year is needed. The files themselves remain unchanged.")}
        </p>
        <button type="submit" class="primary" disabled={busy || !value}>
          {t("Save")}
        </button>
      </form>
      {sources && (
        <>
          <h3>{t("Or use")}</h3>
          <p class="choices">
            {SOURCES.map(([source, name]) => (
              <button key={source} type="button" disabled={busy} onClick={() => void save({ source })}>
                {name}
              </button>
            ))}
          </p>
          <ShiftForm photos={photos} busy={busy} onShift={(shift) => void save({ shift })} />
        </>
      )}
      <p class="choices">
        <button type="button" disabled={busy} onClick={() => void save({ reset: true })}>
          {t("Remove own date")}
        </button>
      </p>
    </Dialog>,
    document.body,
  );
}

/** For a camera with a wrong clock: the right time of one photo moves all of them. */
function ShiftForm({
  photos,
  busy,
  onShift,
}: { photos: Photo[]; busy: boolean; onShift: (minutes: number) => void }) {
  const first = photos
    .map(([, takenAt]) => takenAt)
    .filter((value) => value.includes("T"))
    .sort()[0];
  const [right, setRight] = useState(first?.slice(0, 16) ?? "");
  if (!first) return null;
  const minutes = minutesBetween(first, right);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (minutes) onShift(minutes);
      }}
    >
      <h3>{t("Or shift the time")}</h3>
      <p class="dim">
        {t("In case the clock of the camera was wrong. The earliest item has")} {takenAt(first)}.
      </p>
      <label>
        {t("Right would be")}
        <input
          type="datetime-local"
          value={right}
          onInput={(event) => setRight(event.currentTarget.value)}
        />
      </label>
      <p class="choices">
        <button type="submit" disabled={busy || !minutes}>
          {minutes ? t("All {minutes}", { minutes: shiftText(minutes) }) : t("Shift")}
        </button>
      </p>
    </form>
  );
}

/** What all photos have in common, as a start */
function common(photos: Photo[]): DateParts {
  const [first, ...others] = photos.map(([, takenAt]) => partsOf(takenAt));
  const none = { year: "", month: "", day: "", time: "" };
  if (!first) return none;
  const result = { ...none };
  for (const part of ["year", "month", "day", "time"] as const) {
    if (others.some((other) => other[part] !== first[part])) break;
    result[part] = first[part];
  }
  return result;
}

/** In the timeline, a photo with a number stands for its whole stack. */
export async function withStacks(photos: Photo[]): Promise<string[]> {
  const ids = new Set(photos.map(([id]) => id));
  for (const [id, , , , , , , , stack] of photos) {
    if (stack) for (const [member] of (await api.stack(id)).photos) ids.add(member);
  }
  return [...ids];
}
