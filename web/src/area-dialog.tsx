import { createContext } from "preact";
import { createPortal } from "preact/compat";
import { useContext, useState } from "preact/hooks";
import type { Overview, Photo } from "./api";
import { withStacks } from "./date-dialog";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { useNotify } from "./notify";
import { Dialog } from "./selection";

type Area = Overview["areas"][number];

/** The areas of this account */
export const AreasContext = createContext<Area[]>([]);

/** Who sees the photos of an area */
export function audience({ others }: Pick<Area, "others">): string {
  return others.length ? `Du und ${others.join(", ")}` : "Nur du";
}

/** Moves photos to another area and offers to take it back. Resolves to whether it worked. */
export function useAreaChange(onChanged: () => void) {
  const edits = useEdits();
  const notify = useNotify();
  return async (photos: Photo[], area: Area): Promise<boolean> => {
    const failed = (error: unknown) => notify({ text: errorText(error) });
    try {
      const { changed, undo } = await edits.changeArea(await withStacks(photos), area.id);
      if (!changed) {
        notify({ text: `Schon in „${area.name}“.` });
        return true;
      }
      notify({
        text: `${count(changed, "Aufnahme", "Aufnahmen")} jetzt in „${area.name}“.`,
        undo: () => void undo().then(onChanged, failed),
      });
      onChanged();
      return true;
    } catch (error) {
      failed(error);
      return false;
    }
  };
}

interface Props {
  onArea: (area: Area) => Promise<void>;
  onClose: () => void;
}

export function AreaDialog({ onArea, onClose }: Props) {
  const areas = useContext(AreasContext);
  const [busy, setBusy] = useState(false);
  return createPortal(
    <Dialog title="Wer soll das sehen?" onClose={onClose}>
      <ul>
        {areas.map((area) => (
          <li key={area.id}>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setBusy(true);
                void onArea(area).then(() => setBusy(false));
              }}
            >
              {area.name}
              <small class="dim">{audience(area)}</small>
            </button>
          </li>
        ))}
      </ul>
      <p class="dim">
        Das gilt sofort in der App, auch für Kopien desselben Bilds. Die Datei bleibt in ihrem
        Ordner. Wer den Ordner auf dem Datenspeicher öffnen kann, sieht sie dort weiter. Was ein
        anderes Gerät schon geladen hat, verschwindet dort erst beim nächsten Abgleich.
      </p>
    </Dialog>,
    document.body,
  );
}
