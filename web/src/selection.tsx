import type { ComponentChildren } from "preact";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { type Album, ApiError, type Photo, api } from "./api";
import { AreaDialog, AreasContext, useAreaChange } from "./area-dialog";
import type { Place } from "./collecting";
import { Compare, pixels } from "./compare";
import { DateDialog, useDateChange, withStacks } from "./date-dialog";
import { randomId } from "./edits";
import { useEdits } from "./edits-hook";
import { count, errorText, number, photoDate, photoName } from "./format";
import { Album as AlbumIcon, Heart, Pencil, Share, Trash } from "./icons";
import { useNotify } from "./notify";
import { PhotographerDialog, usePhotographerChange } from "./photographer-dialog";
import { PlaceDialog, usePlaceChange } from "./place-dialog";
import { ShareDialog } from "./share-dialog";
import { TagDialog, changeTags } from "./tag-dialog";
import { useTiles } from "./tiles-hook";

interface Props extends Place {
  /** The index from which tiles can be loaded */
  run: string | undefined;
  photos: Photo[];
  /** This photo is not selected anymore. */
  onRemove: (photo: Photo) => void;
  onDone: () => void;
  /** The timeline now has other photos. */
  onChanged: () => void;
}

/** What can be done with the selected photos */
export function SelectionBar({ run, photos, album, tag, person, onRemove, onDone, onChanged }: Props) {
  const edits = useEdits();
  const notify = useNotify();
  const [busy, setBusy] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const [dating, setDating] = useState(false);
  const [tagging, setTagging] = useState(false);
  const [crediting, setCrediting] = useState(false);
  const [changing, setChanging] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [moving, setMoving] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [looking, setLooking] = useState(false);
  const areas = useContext(AreasContext);
  const changeArea = useAreaChange(onChanged);
  const changePlace = usePlaceChange();
  const changePhotographer = usePhotographerChange();
  const changeDates = useDateChange(onChanged);
  const ids = photos.map(([id]) => id);
  const favorites = ids.length > 0 && ids.every((id) => edits.get(id).favorite);
  const [first, second] = photos;
  const unusable = busy || !ids.length;

  /** Ends the selection only if everything was saved. */
  async function save(task: () => Promise<{ text: string; undo: () => Promise<void> }>) {
    setBusy(true);
    try {
      const { text, undo } = await task();
      const failed = (error: unknown) => notify({ text: errorText(error) });
      notify({ text, undo: () => void undo().catch(failed) });
      onDone();
    } catch (error) {
      notify({ text: problem(error) });
      setBusy(false);
    }
  }

  const favorite = () =>
    save(async () => {
      const changed = ids.filter((id) => Boolean(edits.get(id).favorite) === favorites);
      const value = favorites ? 0 : 1;
      await edits.changeMany(changed, "favorite", value);
      return {
        text: `${pictures(ids.length)} ${value ? "als Favorit markiert" : "kein Favorit mehr"}.`,
        undo: () => edits.changeMany(changed, "favorite", 1 - value),
      };
    });

  const trash = (chosen = photos) =>
    save(async () => {
      const all = await withStacks(chosen);
      await edits.changeMany(all, "trash", 1);
      onChanged();
      return {
        text: `${pictures(all.length)} im Papierkorb.`,
        undo: async () => {
          await edits.changeMany(all, "trash", 0);
          onChanged();
        },
      };
    });

  const remove = (from: Album) =>
    save(async () => {
      await edits.changeAlbum(from.id, "remove", { photos: ids });
      return {
        text: `${pictures(ids.length)} aus dem Album entfernt.`,
        undo: () => edits.changeAlbum(from.id, "add", { photos: ids }),
      };
    });

  const setTags = (tags: string[], present: boolean) =>
    save(async () => {
      const { all, undo } = await changeTags(edits, photos, tags, present);
      edits.collectionsChanged();
      const names = tags.map((name) => `„${name}“`).join(", ");
      return {
        text: `${pictures(all.length)} ${present ? "mit" : "ohne"} ${names}.`,
        undo: async () => {
          await undo();
          edits.collectionsChanged();
        },
      };
    });

  const notThis = (name: string) =>
    save(async () => {
      const undo = await edits.changePeople({ person: name, photos: ids });
      edits.collectionsChanged();
      return {
        text: `${pictures(ids.length)} ohne ${name}.`,
        undo: async () => {
          await undo();
          edits.collectionsChanged();
        },
      };
    });

  const add = (to: Album) =>
    save(async () => {
      const all = await withStacks(photos);
      // Only new ones, so that "undo" does not remove others.
      const known = new Set((await api.search(`album=${to.id}`, new AbortController().signal)).photos.map(([id]) => id));
      const added = all.filter((id) => !known.has(id));
      if (added.length) await edits.changeAlbum(to.id, "add", { photos: added });
      return {
        text: `${pictures(all.length)} in „${to.name}“.`,
        undo: async () => {
          if (added.length) await edits.changeAlbum(to.id, "remove", { photos: added });
        },
      };
    });

  const create = (name: string) =>
    save(async () => {
      const id = randomId();
      await edits.changeAlbum(id, "create", { name, photos: await withStacks(photos) });
      return {
        text: `Album „${name}“ angelegt.`,
        undo: () => edits.changeAlbum(id, "delete"),
      };
    });

  return (
    <div class="selection" role="toolbar" aria-label="Auswahl">
      <p role="status">
        {ids.length ? (
          <button type="button" class="collected" onClick={() => setLooking(true)}>
            {number.format(ids.length)}
            <span> ausgewählt</span>
          </button>
        ) : (
          "Bilder antippen"
        )}
      </p>
      {looking && ids.length > 0 && (
        <CollectedDialog
          run={run}
          photos={photos}
          onRemove={onRemove}
          onClear={onDone}
          onClose={() => setLooking(false)}
        />
      )}
      <button
        type="button"
        class="round"
        aria-label={favorites ? "Kein Favorit mehr" : "Als Favorit markieren"}
        disabled={unusable}
        onClick={favorite}
      >
        <Heart filled={favorites} />
      </button>
      <button
        type="button"
        class="round"
        aria-label="In ein Album"
        disabled={unusable}
        onClick={() => setChoosing(true)}
      >
        <AlbumIcon />
      </button>
      <button
        type="button"
        class="round"
        aria-label="Teilen"
        disabled={unusable}
        onClick={() => setSharing(true)}
      >
        <Share />
      </button>
      <button
        type="button"
        class="round"
        aria-label="Angaben ändern"
        disabled={unusable}
        onClick={() => setChanging(true)}
      >
        <Pencil />
      </button>
      <button
        type="button"
        class="round"
        aria-label="In den Papierkorb"
        disabled={unusable}
        onClick={() => trash()}
      >
        <Trash />
      </button>
      {photos.length === 2 && photos.every(([, , color, isVideo]) => color && !isVideo) && (
        <button type="button" disabled={busy} onClick={() => setComparing(true)}>
          Vergleichen
        </button>
      )}
      {album?.own && (
        <button type="button" disabled={unusable} onClick={() => remove(album)}>
          Aus Album
        </button>
      )}
      {tag && (
        <button type="button" disabled={unusable} onClick={() => setTags([tag], false)}>
          Schlagwort entfernen
        </button>
      )}
      {person && (
        <button type="button" disabled={unusable} onClick={() => notThis(person)}>
          Nicht {person}
        </button>
      )}
      {tagging && (
        <TagDialog
          busy={busy}
          without={tag ? [tag] : []}
          onAdd={(tags) => setTags(tags, true)}
          onClose={() => setTagging(false)}
        />
      )}
      {sharing && <ShareDialog photos={photos} onClose={() => setSharing(false)} />}
      {changing && (
        <Dialog title="Angaben ändern" onClose={() => setChanging(false)}>
          <ul>
            {(
              [
                ["Datum festlegen", setDating],
                ["Ort festlegen", setPlacing],
                ["Schlagwörter", setTagging],
                ["Fotografiert von", setCrediting],
                ...(areas.length > 1 ? [["Wer das sehen darf", setMoving] as const] : []),
              ] as const
            ).map(([name, open]) => (
              <li key={name}>
                <button
                  type="button"
                  onClick={() => {
                    setChanging(false);
                    open(true);
                  }}
                >
                  {name}
                </button>
              </li>
            ))}
          </ul>
        </Dialog>
      )}
      {placing && (
        <PlaceDialog
          onTown={async (town) => {
            if (await changePlace(photos, town, () => edits.collectionsChanged())) onDone();
          }}
          onClose={() => setPlacing(false)}
        />
      )}
      {moving && (
        <AreaDialog
          onArea={async (area) => {
            if (await changeArea(photos, area)) onDone();
          }}
          onClose={() => setMoving(false)}
        />
      )}
      {comparing && first && second && (
        <Compare
          items={[first, second].map((photo) => ({
            photo,
            title: photoDate(photo),
            detail: pixels(photo),
          }))}
          onKeep={(id) => {
            setComparing(false);
            void trash(photos.filter((photo) => photo[0] !== id));
          }}
          onClose={() => setComparing(false)}
        />
      )}
      {crediting && (
        <PhotographerDialog
          onName={async (name) => {
            if (await changePhotographer(photos, name, () => edits.collectionsChanged())) onDone();
          }}
          onClose={() => setCrediting(false)}
        />
      )}
      {dating && (
        <DateDialog
          photos={photos}
          sources
          onChange={async (change) => {
            if (await changeDates(photos, change)) onDone();
          }}
          onClose={() => setDating(false)}
        />
      )}
      {choosing && (
        <AlbumDialog
          busy={busy}
          without={album?.id}
          onAdd={add}
          onCreate={create}
          onClose={() => setChoosing(false)}
        />
      )}
    </div>
  );
}

const SHOWN = 200;

interface CollectedProps extends Pick<Props, "run" | "photos" | "onRemove"> {
  onClear: () => void;
  onClose: () => void;
}

/** Photos may come from several pages, so this is the only place that shows all of them. */
function CollectedDialog({ run, photos, onRemove, onClear, onClose }: CollectedProps) {
  const edits = useEdits();
  // The latest ones first, because those are most likely a mistake.
  const shown = [...photos].reverse().slice(0, SHOWN);
  const tiles = useTiles(run, shown.map(([id]) => id));
  return (
    <Dialog title="Auswahl" onClose={onClose}>
      <p class="dim">
        {pictures(photos.length)}. Antippen nimmt ein Bild heraus. Die Auswahl bleibt, wenn du zu anderen
        Seiten gehst.
      </p>
      <div class="tiles">
        {shown.map((photo) => (
          <button
            key={photo[0]}
            type="button"
            class="cell"
            aria-label={`${photoName(photo)} herausnehmen`}
            style={{ backgroundColor: `#${photo[2]}` }}
            onClick={() => onRemove(photo)}
          >
            {tiles.get(photo[0]) && (
              <img
                src={tiles.get(photo[0])}
                alt=""
                style={{ transform: `rotate(${edits.get(photo[0]).rotation}deg)` }}
              />
            )}
          </button>
        ))}
      </div>
      {photos.length > SHOWN && (
        <p class="dim">{number.format(photos.length - SHOWN)} weitere sind nicht zu sehen.</p>
      )}
      <p class="choices">
        <button type="button" onClick={onClear}>
          Auswahl aufheben
        </button>
      </p>
    </Dialog>
  );
}

interface DialogProps {
  busy: boolean;
  /** The album that already contains all photos */
  without: string | undefined;
  onAdd: (album: Album) => void;
  onCreate: (name: string) => void;
  onClose: () => void;
}

function AlbumDialog({ busy, without, onAdd, onCreate, onClose }: DialogProps) {
  const [albums, setAlbums] = useState<Album[]>([]);
  useEffect(() => {
    let current = true;
    api.albums().then(
      (found) => current && setAlbums(found.albums.filter(({ own }) => own)),
      () => {}, // a new album is still possible
    );
    return () => {
      current = false;
    };
  }, []);
  const others = albums.filter(({ id }) => id !== without);
  return (
    <Dialog title="In ein Album" onClose={onClose}>
      <NameForm label="Neues Album" action="Anlegen" busy={busy} onSubmit={onCreate} />
      {others.length > 0 && (
        <ul>
          {others.map((album) => (
            <li key={album.id}>
              <button type="button" disabled={busy} onClick={() => onAdd(album)}>
                {album.name}
                <small class="dim">{count(album.photos, "Aufnahme", "Aufnahmen")}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}

interface NameFormProps {
  label: string;
  action: string;
  name?: string;
  longest?: number;
  busy: boolean;
  /** Typing can start at once. Only where the dialog is about the name */
  focus?: boolean;
  onSubmit: (name: string) => void;
}

export function NameForm({ label, action, name = "", longest = 100, busy, focus, onSubmit }: NameFormProps) {
  const [text, setText] = useState(name);
  const clean = text.trim();
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (clean) onSubmit(clean);
      }}
    >
      <label>
        {label}
        <input
          autocomplete="off"
          autofocus={focus}
          enterkeyhint="done"
          maxLength={longest}
          value={text}
          onInput={(event) => setText(event.currentTarget.value)}
        />
      </label>
      <button type="submit" class="primary" disabled={busy || !clean}>
        {action}
      </button>
    </form>
  );
}

interface FrameProps {
  title: string;
  onClose: () => void;
  children: ComponentChildren;
}

export function Dialog({ title, onClose, children }: FrameProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  // At once, because phones only open the keyboard as an answer to a tap.
  useLayoutEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog
      ref={dialog}
      aria-label={title}
      onClose={onClose}
      onClick={(event) => {
        // Only the area around the content belongs to the dialog itself.
        if (event.target === dialog.current) dialog.current?.close();
      }}
    >
      <div>
        <header>
          <h2>{title}</h2>
          <button
            type="button"
            class="round"
            aria-label="Schließen"
            onClick={() => dialog.current?.close()}
          >
            ✕
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

/** Rename and delete, for the page of an album made by hand */
export function AlbumTools({ album, onDeleted }: { album: Album; onDeleted: () => void }) {
  const edits = useEdits();
  const notify = useNotify();
  const [renaming, setRenaming] = useState(false);
  const [busy, setBusy] = useState(false);

  async function rename(name: string) {
    setBusy(true);
    try {
      await edits.changeAlbum(album.id, "rename", { name });
      setRenaming(false);
    } catch (error) {
      notify({ text: errorText(error) });
    }
    setBusy(false);
  }

  async function remove() {
    setBusy(true);
    try {
      await edits.changeAlbum(album.id, "delete");
      notify({ text: "Album gelöscht. Die Bilder bleiben.", undo: () => void restore() });
      onDeleted();
    } catch (error) {
      notify({ text: errorText(error) });
      setBusy(false);
    }
  }

  const restore = () =>
    edits.changeAlbum(album.id, "restore").catch((error) => notify({ text: errorText(error) }));

  return (
    <p class="choices">
      <button type="button" disabled={busy} onClick={() => setRenaming(true)}>
        Umbenennen
      </button>
      <button type="button" disabled={busy} onClick={remove}>
        Album löschen
      </button>
      {renaming && (
        <Dialog title="Album umbenennen" onClose={() => setRenaming(false)}>
          <NameForm label="Name" action="Speichern" name={album.name} busy={busy} focus onSubmit={rename} />
        </Dialog>
      )}
    </p>
  );
}

const pictures = (value: number) => count(value, "Aufnahme", "Aufnahmen");

function problem(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) {
    return "Ein Album kann nur Bilder aus einem Bereich enthalten.";
  }
  return errorText(error);
}
