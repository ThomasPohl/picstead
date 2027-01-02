import { createPortal } from "preact/compat";
import { useEffect, useState } from "preact/hooks";
import { type Photo, api } from "./api";
import { withStacks } from "./date-dialog";
import type { Edits } from "./edits";
import { Dialog } from "./selection";
import { tagsOf } from "./tags";
import { t } from "./i18n";

/** Adds or removes tags of photos and their stacks. Returns how to take that back. */
export async function changeTags(
  edits: Edits,
  photos: Photo[],
  tags: string[],
  present: boolean,
): Promise<{ all: string[]; undo: () => Promise<void> }> {
  const all = await withStacks(photos);
  const done: [tag: string, photos: string[]][] = [];
  for (const tag of tags) done.push([tag, await edits.changeTag(all, tag, present)]);
  return {
    all,
    undo: async () => {
      for (const [tag, changed] of done) {
        if (changed.length) await edits.changeTag(changed, tag, !present);
      }
    },
  };
}

interface Props {
  busy: boolean;
  /** Tags that all photos already have */
  without: string[];
  onAdd: (tags: string[]) => void;
  onClose: () => void;
}

/** Asks for new tags and offers those that exist. */
export function TagDialog({ busy, without, onAdd, onClose }: Props) {
  const [text, setText] = useState("");
  const [known, setKnown] = useState<string[]>([]);
  useEffect(() => {
    let current = true;
    api.suggestions().then(
      ({ tags }) => current && setKnown(tags),
      () => {}, // a new tag is still possible
    );
    return () => {
      current = false;
    };
  }, []);
  const wanted = tagsOf(text);
  const has = new Set(without.map((tag) => tag.toLowerCase()));
  const start = text.trim().toLowerCase();
  const others = known.filter(
    (tag) => !has.has(tag.toLowerCase()) && tag.toLowerCase().includes(start),
  );
  return createPortal(
    <Dialog title={t("Add tag")} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (wanted.length) onAdd(wanted);
        }}
      >
        <label>
          {t("Tag")}
          <input
            autocomplete="off"
            enterkeyhint="done"
            maxLength={200}
            placeholder={t("e.g. garden")}
            value={text}
            onInput={(event) => setText(event.currentTarget.value)}
          />
        </label>
        <button type="submit" class="primary" disabled={busy || !wanted.length}>
          {t("Add")}
        </button>
      </form>
      {others.length > 0 && (
        <p class="choices">
          {others.map((tag) => (
            <button key={tag} type="button" disabled={busy} onClick={() => onAdd([tag])}>
              {tag}
            </button>
          ))}
        </p>
      )}
    </Dialog>,
    document.body,
  );
}
