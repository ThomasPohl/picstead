import { createPortal } from "preact/compat";
import { useEffect, useState } from "preact/hooks";
import { type Photo, api } from "./api";
import { withStacks } from "./date-dialog";
import { useEdits } from "./edits-hook";
import { count, errorText } from "./format";
import { useNotify } from "./notify";
import { Dialog, NameForm } from "./selection";
import { t } from "./i18n";

/** Saves who took these photos and offers to take it back. Resolves to whether it worked. */
export function usePhotographerChange() {
  const edits = useEdits();
  const notify = useNotify();
  return async (photos: Photo[], name: string | null, refresh: () => void): Promise<boolean> => {
    const failed = (error: unknown) => notify({ text: errorText(error) });
    try {
      const all = await withStacks(photos);
      const undo = await edits.changePhotographer(all, name);
      const what = count(all.length, t("item"), t("items"));
      notify({
        text: name ? t("{what} by {name}.", { what, name }) : t("Own name of {what} removed.", { what }),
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
  onName: (name: string | null) => Promise<void>;
  onClose: () => void;
}

/** Asks who took the selected photos */
export function PhotographerDialog({ onName, onClose }: Props) {
  const [busy, setBusy] = useState(false);
  const known = usePhotographers();
  async function save(name: string | null) {
    setBusy(true);
    await onName(name);
    setBusy(false);
  }
  return createPortal(
    <Dialog title={t("Taken by")} onClose={onClose}>
      <NameForm label={t("Name")} action={t("Save")} longest={50} busy={busy} onSubmit={save} />
      <p class="dim">
        {t("You can also assign a person to a camera permanently, under “Collections”, “Cameras”.")}
      </p>
      {known.length > 0 && (
        <p class="choices">
          {known.map((name) => (
            <button key={name} type="button" disabled={busy} onClick={() => void save(name)}>
              {name}
            </button>
          ))}
        </p>
      )}
      <p class="choices">
        <button type="button" disabled={busy} onClick={() => void save(null)}>
          {t("Remove own name")}
        </button>
      </p>
    </Dialog>,
    document.body,
  );
}

/** Names to choose from. Empty until they are loaded, typing always works. */
export function usePhotographers(): string[] {
  const [names, setNames] = useState<string[]>([]);
  useEffect(() => {
    let current = true;
    api.suggestions().then(({ photographers }) => current && setNames(photographers), () => {});
    return () => {
      current = false;
    };
  }, []);
  return names;
}
