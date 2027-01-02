import { useEffect, useState } from "preact/hooks";
import { ApiError, type Camera, type CameraOwner, api } from "./api";
import { useEdits } from "./edits-hook";
import { count, errorText, takenAt } from "./format";
import { useNotify } from "./notify";
import { usePhotographers } from "./photographer-dialog";
import { EMPTY, searchAddress } from "./search";
import { Dialog } from "./selection";
import { PageHeader } from "./page-header";
import { t } from "./i18n";

export const CAMERAS = "#cameras";

interface Props {
  /** Changes with every new index */
  state: string | undefined;
  onError: (error: unknown) => void;
}

/** Says who used which camera and when */
export function CamerasPage({ state, onError }: Props) {
  const edits = useEdits();
  const notify = useNotify();
  const { collectionVersion } = edits;
  const [cameras, setCameras] = useState<Camera[] | null>(null);
  const [problem, setProblem] = useState("");
  const [editing, setEditing] = useState<Camera | null>(null);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.cameras().then(
      (found) => current && setCameras(found),
      (error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) onError(error);
        else setProblem(errorText(error));
      },
    );
    return () => {
      current = false;
    };
  }, [state, collectionVersion, onError]);

  async function save(camera: string, owners: CameraOwner[]) {
    const failed = (error: unknown) => notify({ text: errorText(error) });
    try {
      const undo = await edits.changeCamera(camera, owners);
      notify({ text: t("{camera} saved.", { camera }), undo: () => void undo().catch(failed) });
      setEditing(null);
    } catch (error) {
      failed(error);
    }
  }

  return (
    <main class="photos cameras" aria-busy={state !== undefined && !cameras && !problem}>
      <PageHeader title={t("Cameras")} back={["#collections", t("Collections")]} />
      <p role="status" class={problem ? "warning" : "dim"}>
        {problem ||
          (cameras &&
            (cameras.length
              ? t("Who took photos with what? The name applies to all photos of the camera, or only to a period if you like.")
              : t("No photos with a known camera yet.")))}
      </p>
      <ul>
        {cameras?.map((camera) => (
          <li key={camera.camera}>
            <span>
              <a href={searchAddress({ ...EMPTY, camera: camera.camera })}>{camera.camera}</a>
              <small class="dim">{used(camera)}</small>
              {camera.owners.map((owner) => (
                <small key={`${owner.name}${owner.since}${owner.until}`}>{described(owner)}</small>
              ))}
            </span>
            <button
              type="button"
              aria-label={t("{camera}: assign person", { camera: camera.camera })}
              onClick={() => setEditing(camera)}
            >
              {camera.owners.length ? t("Change") : t("Assign")}
            </button>
          </li>
        ))}
      </ul>
      {editing && (
        <OwnersDialog
          camera={editing}
          onSave={(owners) => save(editing.camera, owners)}
          onClose={() => setEditing(null)}
        />
      )}
    </main>
  );
}

function used({ photos, first, last }: Camera): string {
  const years = first && last && first !== last ? t("{first} to {last}", { first, last }) : first;
  return [count(photos, t("item"), t("items")), years].filter(Boolean).join(" · ");
}

export function described({ name, since, until }: CameraOwner): string {
  const from = since && t("from {since}", { since: takenAt(since) });
  const to = until && t("until {until}", { until: takenAt(until) });
  return [name, from, to].filter(Boolean).join(" ");
}

interface DialogProps {
  camera: Camera;
  onSave: (owners: CameraOwner[]) => Promise<void>;
  onClose: () => void;
}

const NOBODY: CameraOwner = { name: "", since: null, until: null };

function OwnersDialog({ camera, onSave, onClose }: DialogProps) {
  const [owners, setOwners] = useState(camera.owners.length ? camera.owners : [NOBODY]);
  const [busy, setBusy] = useState(false);
  const known = usePhotographers();
  const set = (index: number, change: Partial<CameraOwner>) =>
    setOwners((old) => old.map((owner, at) => (at === index ? { ...owner, ...change } : owner)));
  const wrong = owners.some(({ since, until }) => since && until && since > until);

  return (
    <Dialog title={camera.camera} onClose={onClose}>
      <form
        class="owners"
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          const filled = owners.map((owner) => ({ ...owner, name: owner.name.trim() }));
          await onSave(filled.filter(({ name }) => name));
          setBusy(false);
        }}
      >
        {owners.map((owner, index) => (
          <fieldset key={index}>
            <label>
              {t("Name")}
              <input
                list="photographers"
                autocomplete="off"
                maxLength={50}
                value={owner.name}
                onInput={(event) => set(index, { name: event.currentTarget.value })}
              />
            </label>
            <label>
              {t("From")}
              <input
                type="date"
                value={owner.since ?? ""}
                onInput={(event) => set(index, { since: event.currentTarget.value || null })}
              />
            </label>
            <label>
              {t("Until")}
              <input
                type="date"
                value={owner.until ?? ""}
                onInput={(event) => set(index, { until: event.currentTarget.value || null })}
              />
            </label>
          </fieldset>
        ))}
        <datalist id="photographers">
          {known.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
        <p class={wrong ? "warning" : "dim"}>
          {wrong
            ? t("The end is before the start.")
            : t("Without dates, the name always applies. An empty name removes the assignment.")}
        </p>
        <button type="button" onClick={() => setOwners((old) => [...old, NOBODY])}>
          {t("Another person")}
        </button>
        <button type="submit" class="primary" disabled={busy || wrong}>
          {t("Save")}
        </button>
      </form>
    </Dialog>
  );
}
