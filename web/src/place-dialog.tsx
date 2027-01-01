import { createPortal } from "preact/compat";
import { useEffect, useState } from "preact/hooks";
import { type Photo, type Town, api } from "./api";
import { withStacks } from "./date-dialog";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { useNotify } from "./notify";
import { Dialog } from "./selection";

const PAUSE = 200; // milliseconds after the last letter

/** Saves the town of these photos and offers to take it back. Resolves to whether it worked. */
export function usePlaceChange() {
  const edits = useEdits();
  const notify = useNotify();
  return async (photos: Photo[], town: Town | null, refresh: () => void): Promise<boolean> => {
    const failed = (error: unknown) => notify({ text: errorText(error) });
    try {
      const all = await withStacks(photos);
      const undo = await edits.changePlace(all, town?.id ?? null);
      const what = count(all.length, "Aufnahme", "Aufnahmen");
      notify({
        text: town ? `${what} mit Ort ${town.name}.` : `Eigener Ort bei ${what} entfernt.`,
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
  onTown: (town: Town | null) => Promise<void>;
  onClose: () => void;
}

/** Asks for a town by its name */
export function PlaceDialog({ onTown, onClose }: Props) {
  const [text, setText] = useState("");
  const [towns, setTowns] = useState<Town[] | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const wanted = text.trim();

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

  async function save(town: Town | null) {
    setBusy(true);
    await onTown(town);
    setBusy(false);
  }

  return createPortal(
    <Dialog title="Ort festlegen" onClose={onClose}>
      <form onSubmit={(event) => event.preventDefault()}>
        <label>
          Stadt oder Gemeinde
          <input
            type="search"
            autocomplete="off"
            maxLength={100}
            placeholder="z. B. Hallstatt"
            value={text}
            onInput={(event) => setText(event.currentTarget.value)}
          />
        </label>
      </form>
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem || (towns && !towns.length && "Keinen Ort mit diesem Namen gefunden.")}
      </p>
      <ul>
        {towns?.map((town) => (
          <li key={town.id}>
            <button type="button" disabled={busy} onClick={() => void save(town)}>
              {town.name}
              <small class="dim">{[town.near && `bei ${town.near}`, town.country].filter(Boolean).join(", ")}</small>
            </button>
          </li>
        ))}
      </ul>
      <p class="choices">
        <button type="button" disabled={busy} onClick={() => void save(null)}>
          Eigenen Ort entfernen
        </button>
      </p>
    </Dialog>,
    document.body,
  );
}
