import { createPortal } from "preact/compat";
import { useState } from "preact/hooks";
import type { Info } from "./api";
import { Dialog } from "./selection";
import { t } from "./i18n";

const LONGEST = 1000;

interface Props {
  caption: Info["caption"];
  onSave: (text: string | null) => Promise<void>;
  onClose: () => void;
}

/** Asks what there is to say about a photo */
export function CaptionDialog({ caption, onSave, onClose }: Props) {
  const [text, setText] = useState(caption?.text ?? "");
  const [busy, setBusy] = useState(false);
  const clean = text.trim();

  async function save(value: string | null) {
    setBusy(true);
    await onSave(value);
    setBusy(false);
  }

  return createPortal(
    <Dialog title={t("Description")} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (clean) void save(clean);
        }}
      >
        <label>
          {t("What does it show?")}
          <textarea
            rows={4}
            maxLength={LONGEST}
            value={text}
            onInput={(event) => setText(event.currentTarget.value)}
          />
        </label>
        <p class="dim">{t("The search also finds the photo by this text. The file remains unchanged.")}</p>
        <button type="submit" class="primary" disabled={busy || !clean || clean === caption?.text}>
          {t("Save")}
        </button>
      </form>
      {caption?.hand && (
        <p class="choices">
          <button type="button" disabled={busy} onClick={() => void save(null)}>
            {t("Remove own description")}
          </button>
        </p>
      )}
    </Dialog>,
    document.body,
  );
}
