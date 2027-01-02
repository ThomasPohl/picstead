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
import { MayChange, MayDelete } from "./rights";
import { ShareDialog } from "./share-dialog";
import { TagDialog, changeTags } from "./tag-dialog";
import { useTiles } from "./tiles-hook";
import { t } from "./i18n";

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
  const mayChange = useContext(MayChange);
  const mayDelete = useContext(MayDelete);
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
        text: `${pictures(ids.length)} ${value ? t("marked as favorite") : t("no favorite any more")}.`,
        undo: () => edits.changeMany(changed, "favorite", 1 - value),
      };
    });

  const trash = (chosen = photos) =>
    save(async () => {
      const all = await withStacks(chosen);
      await edits.changeMany(all, "trash", 1);
      onChanged();
      return {
        text: t("{count} in the trash.", { count: pictures(all.length) }),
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
        text: t("{count} removed from the album.", { count: pictures(ids.length) }),
        undo: () => edits.changeAlbum(from.id, "add", { photos: ids }),
      };
    });

  const setTags = (tags: string[], present: boolean) =>
    save(async () => {
      const { all, undo } = await changeTags(edits, photos, tags, present);
      edits.collectionsChanged();
      const names = tags.map((name) => t("“{text}”", { text: name })).join(", ");
      return {
        text: `${pictures(all.length)} ${present ? t("with") : t("without")} ${names}.`,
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
        text: t("{count} without {name}.", { count: pictures(ids.length), name }),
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
        text: t("{count} in “{name}”.", { count: pictures(all.length), name: to.name }),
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
        text: t("Album “{name}” created.", { name }),
        undo: () => edits.changeAlbum(id, "delete"),
      };
    });

  return (
    <div class="selection" role="toolbar" aria-label={t("Selection")}>
      <p role="status">
        {ids.length ? (
          <button type="button" class="collected" onClick={() => setLooking(true)}>
            {number.format(ids.length)}
            <span> {t("selected")}</span>
          </button>
        ) : (
          t("Tap photos")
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
      {mayChange && (
        <button
          type="button"
          class="round"
          aria-label={favorites ? t("Remove from favorites") : t("Mark as favorite")}
          disabled={unusable}
          onClick={favorite}
        >
          <Heart filled={favorites} />
        </button>
      )}
      {mayChange && (
        <button
          type="button"
          class="round"
          aria-label={t("Add to album")}
          disabled={unusable}
          onClick={() => setChoosing(true)}
        >
          <AlbumIcon />
        </button>
      )}
      <button
        type="button"
        class="round"
        aria-label={t("Share")}
        disabled={unusable}
        onClick={() => setSharing(true)}
      >
        <Share />
      </button>
      {mayChange && (
        <button
          type="button"
          class="round"
          aria-label={t("Change details")}
          disabled={unusable}
          onClick={() => setChanging(true)}
        >
          <Pencil />
        </button>
      )}
      {mayDelete && (
        <button
          type="button"
          class="round"
          aria-label={t("Move to trash")}
          disabled={unusable}
          onClick={() => trash()}
        >
          <Trash />
        </button>
      )}
      {photos.length === 2 && photos.every(([, , color, isVideo]) => color && !isVideo) && (
        <button type="button" disabled={busy} onClick={() => setComparing(true)}>
          {t("Compare")}
        </button>
      )}
      {mayChange && album?.own && (
        <button type="button" disabled={unusable} onClick={() => remove(album)}>
          {t("Remove from album")}
        </button>
      )}
      {mayChange && tag && (
        <button type="button" disabled={unusable} onClick={() => setTags([tag], false)}>
          {t("Remove tag")}
        </button>
      )}
      {mayChange && person && (
        <button type="button" disabled={unusable} onClick={() => notThis(person)}>
          {t("Remove the name {name}", { name: person })}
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
        <Dialog title={t("Change details")} onClose={() => setChanging(false)}>
          <ul>
            {(
              [
                [t("Set date"), setDating],
                [t("Set place"), setPlacing],
                [t("Tags"), setTagging],
                [t("Taken by"), setCrediting],
                ...(areas.length > 1 ? [[t("Who may see this"), setMoving] as const] : []),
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
          onKeep={
            mayDelete
              ? (id) => {
                  setComparing(false);
                  void trash(photos.filter((photo) => photo[0] !== id));
                }
              : undefined
          }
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
    <Dialog title={t("Selection")} onClose={onClose}>
      <p class="dim">
        {t("{count}. Tap a photo to take it out. The selection stays when you go to other pages.", { count: pictures(photos.length) })}
      </p>
      <div class="tiles">
        {shown.map((photo) => (
          <button
            key={photo[0]}
            type="button"
            class="cell"
            aria-label={t("Take out {photo}", { photo: photoName(photo) })}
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
        <p class="dim">{t("{number} more are not shown.", { number: number.format(photos.length - SHOWN) })}</p>
      )}
      <p class="choices">
        <button type="button" onClick={onClear}>
          {t("Clear selection")}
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
    <Dialog title={t("Add to album")} onClose={onClose}>
      <NameForm label={t("New album")} action={t("Create")} busy={busy} onSubmit={onCreate} />
      {others.length > 0 && (
        <ul>
          {others.map((album) => (
            <li key={album.id}>
              <button type="button" disabled={busy} onClick={() => onAdd(album)}>
                {album.name}
                <small class="dim">{count(album.photos, t("item"), t("items"))}</small>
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
            aria-label={t("Close")}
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
      notify({ text: t("Album deleted. The photos stay."), undo: () => void restore() });
      onDeleted();
    } catch (error) {
      notify({ text: errorText(error) });
      setBusy(false);
    }
  }

  const restore = () =>
    edits.changeAlbum(album.id, "restore").catch((error) => notify({ text: errorText(error) }));

  if (!useContext(MayChange)) return null;
  return (
    <p class="choices">
      <button type="button" disabled={busy} onClick={() => setRenaming(true)}>
        {t("Rename")}
      </button>
      <button type="button" disabled={busy} onClick={remove}>
        {t("Delete album")}
      </button>
      {renaming && (
        <Dialog title={t("Rename album")} onClose={() => setRenaming(false)}>
          <NameForm label={t("Name")} action={t("Save")} name={album.name} busy={busy} focus onSubmit={rename} />
        </Dialog>
      )}
    </p>
  );
}

const pictures = (value: number) => count(value, t("item"), t("items"));

function problem(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) {
    return t("An album can only contain photos from one area.");
  }
  return errorText(error);
}
