import { createContext } from "preact";
import { createPortal } from "preact/compat";
import { useContext, useState } from "preact/hooks";
import type { Overview, Photo } from "./api";
import { withStacks } from "./date-dialog";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { useNotify } from "./notify";
import { Dialog } from "./selection";
import { t } from "./i18n";

type Area = Overview["areas"][number];

/** The areas of this account */
export const AreasContext = createContext<Area[]>([]);

/** Who sees the photos of an area */
export function audience({ others }: Pick<Area, "others">): string {
  return others.length ? t("You and {names}", { names: others.join(", ") }) : t("Only you");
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
        notify({ text: t("Already in “{name}”.", { name: area.name }) });
        return true;
      }
      notify({
        text: t("{changed} now in “{name}”.", { changed: count(changed, t("item"), t("items")), name: area.name }),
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
    <Dialog title={t("Who should see this?")} onClose={onClose}>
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
        {t("This applies in the app at once, also to copies of the same photo. The file stays in its folder until somebody also moves it under “Sort into folders”, if this is allowed. Whoever can open the folder on the storage still sees it there. What another device has loaded already disappears there with its next update.")}
      </p>
    </Dialog>,
    document.body,
  );
}
