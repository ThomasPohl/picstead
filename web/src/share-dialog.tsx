import { createPortal } from "preact/compat";
import { useEffect, useState } from "preact/hooks";
import type { Photo } from "./api";
import { useEdits } from "./edits-hook";
import { exportCopy, exportOriginal, uniqueNames } from "./export";
import { count, errorText, fileSize } from "./format";
import { Dialog } from "./selection";
import { t } from "./i18n";

/** All of them are in memory at the same time. */
const MOST = 50;

interface Props {
  photos: Photo[];
  onClose: () => void;
}

/**
 * Prepares the files first, because browsers only share right after a tap.
 * Nothing leaves the device before.
 */
export function ShareDialog({ photos, onClose }: Props) {
  const edits = useEdits();
  const [exact, setExact] = useState(false);
  const [done, setDone] = useState(0);
  const [files, setFiles] = useState<File[] | null>(null);
  const [problem, setProblem] = useState("");
  const tooMany = photos.length > MOST;
  const videos = photos.some(([, , , isVideo]) => isVideo);

  useEffect(() => {
    if (tooMany) return;
    const stop = new AbortController();
    setDone(0);
    setFiles(null);
    setProblem("");
    async function prepare() {
      const ready: File[] = [];
      for (const photo of photos) {
        const { rotation } = edits.get(photo[0]);
        ready.push(
          await (exact
            ? exportOriginal(photo, stop.signal)
            : exportCopy(photo, rotation, stop.signal)),
        );
        if (stop.signal.aborted) return;
        setDone(ready.length);
      }
      setFiles(uniqueNames(ready));
    }
    prepare().catch((error) => {
      if (stop.signal.aborted) return;
      setProblem(errorText(error));
    });
    return () => stop.abort();
    // The photos stay the same while the dialog is open.
  }, [exact, tooMany]);

  const total = files?.reduce((sum, { size }) => sum + size, 0) ?? 0;
  return createPortal(
    <Dialog title={t("Share {count}", { count: count(photos.length, t("item"), t("items")) })} onClose={onClose}>
      {tooMany ? (
        <p>{t("At most")} {MOST} {t("items can be shared at once. Please choose fewer.")}</p>
      ) : (
        <>
          <label class="check">
            <input
              type="checkbox"
              checked={exact}
              onChange={(event) => setExact(event.currentTarget.checked)}
            />
            {t("Original files")}
          </label>
          <p class="dim">
            {exact
              ? t("Unchanged and with all details, often also with the exact location.")
              : t("Photos rotated as shown here, with date and without location.{value}", { value: videos ? t(" Videos may contain their location.") : "" })}
          </p>
          <p role="status" class={problem ? "warning" : ""}>
            {problem ||
              (files ? t("Ready, {total}", { total: fileSize(total) }) : t("{done} of {count} prepared …", { done, count: photos.length }))}
          </p>
          <p class="choices">
            <DeliverButtons files={files} onDone={onClose} onProblem={setProblem} />
          </p>
        </>
      )}
    </Dialog>,
    document.body,
  );
}

interface DeliverProps {
  /** null while they are not ready */
  files: File[] | null;
  onDone?: () => void;
  onProblem: (text: string) => void;
}

/** Buttons that hand files to another app or save them */
export function DeliverButtons({ files, onDone, onProblem }: DeliverProps) {
  async function share() {
    if (!files) return;
    try {
      await navigator.share({ files });
      onDone?.();
    } catch (error) {
      // Somebody closed the sheet of the system.
      if (error instanceof DOMException && error.name === "AbortError") return;
      onProblem(t("The device cannot share these files."));
    }
  }

  async function save() {
    for (const file of files ?? []) {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(file);
      link.download = file.name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
      // Browsers drop downloads that start at the same time.
      await new Promise((next) => setTimeout(next, 300));
    }
    onDone?.();
  }

  const shareable = Boolean(files && navigator.canShare?.({ files }));
  return (
    <>
      {(shareable || !files) && "canShare" in navigator && (
        <button type="button" disabled={!files} onClick={() => void share()}>
          {t("Share")}
        </button>
      )}
      {!isHomeScreenApp() && (
        <button type="button" disabled={!files} onClick={() => void save()}>
          {t("Download")}
        </button>
      )}
    </>
  );
}

/**
 * On the iPhone, an app on the home screen would show a downloaded file without a way back.
 * The sheet of the system can save files too.
 */
function isHomeScreenApp(): boolean {
  return "standalone" in navigator && navigator.standalone === true;
}
