import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import type { ComponentChildren } from "preact";
import { type Cleanup, type Copy, type EditField, type Overview, api } from "./api";
import { Compare } from "./compare";
import { count, day, fileSize, number, takenAt } from "./format";
import { type Edits } from "./edits";
import { useEdits } from "./edits-hook";
import { PACK_SIZE, unpack } from "./library";
import { REVIEWS, reviewAddress } from "./review-page";
import { PageHeader } from "./page-header";
import { EmptyTrash } from "./trash";
import { t } from "./i18n";

export const CLEANUP = "#cleanup";
/** The same page, at its last part */
export const TRASH = `${CLEANUP}?trash`;

type Version = Cleanup["versions"]["groups"][number][number];

interface Props {
  areas: Overview["areas"];
  /** Changes with every new index and every change of the trash */
  state: string | undefined;
  /** Whether to start at the trash */
  atTrash: boolean;
  onChanged: () => Promise<void>;
  onError: (error: unknown) => void;
}

/** Duplicates, other versions, suggestions and the trash. */
export function CleanupPage({ areas, state, atTrash, onChanged, onError }: Props) {
  const edits = useEdits();
  const [data, setData] = useState<Cleanup | null>(null);
  /** The chosen copy by group, if it is not the suggested one */
  const [kept, setKept] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [comparing, setComparing] = useState<Version[] | null>(null);
  const [notice, setNotice] = useState<{ text: string; undo?: () => void } | null>(null);
  useLayoutEffect(() => window.scrollTo(0, 0), []);

  useEffect(() => {
    if (state === undefined) return;
    let current = true;
    api.cleanup().then((loaded) => current && setData(loaded), onError);
    return () => {
      current = false;
    };
  }, [state, onError]);

  const trash = useRef<HTMLHeadingElement>(null);
  const loaded = data !== null;
  useLayoutEffect(() => {
    if (loaded && atTrash) trash.current?.scrollIntoView();
  }, [loaded, atTrash]);

  const tiles = useTiles(data);

  async function save(changes: Decision[], message: string, undo: Decision[]) {
    setBusy(true);
    setNotice(null);
    const saved = await saveAll(edits, changes);
    if (!saved) {
      setNotice({ text: t("Not everything was saved. Please try again.") });
    } else if (undo.length) {
      setNotice({ text: message, undo: () => void save(undo, "", []) });
    }
    await onChanged();
    setBusy(false);
  }

  const keepOf = (group: Copy[]) =>
    group.find(({ id }) => id === kept[keyOf(group)])?.id ?? group[0]?.id ?? "";
  const othersOf = (group: Copy[]) => group.filter(({ id }) => id !== keepOf(group));

  /** Hides all but the chosen one. That one becomes a favorite if a hidden one was. */
  function tidy(groups: Copy[][]) {
    const others = groups.flatMap(othersOf);
    const favorites = groups
      .filter((group) => othersOf(group).some(({ favorite }) => favorite))
      .filter((group) => !group.find(({ id }) => id === keepOf(group))?.favorite)
      .map(keepOf);
    const all = (value: 0 | 1): Decision[] => [
      ...favorites.map((id): Decision => [id, "favorite", value]),
      ...others.map(({ id }): Decision => [id, "trash", value]),
    ];
    const what = count(others.length, t("copy"), t("copies"));
    void save(all(1), t("{what} in the trash.", { what }), all(0));
  }

  function keepAll(group: Copy[]) {
    const all = (value: 0 | 1) =>
      othersOf(group).map(({ id }): Decision => [id, "distinct", value]);
    void save(all(1), t("All versions stay."), all(0));
  }

  const groups = data?.duplicates.groups ?? [];
  const versions = data?.versions.groups ?? [];
  const common = {
    busy,
    keepOf,
    onKeep: (group: Copy[], id: string) => setKept((old) => ({ ...old, [keyOf(group)]: id })),
    onTidy: tidy,
  };

  return (
    <main class="cleanup" aria-busy={busy || !data}>
      <PageHeader title={t("Clean up")} back={["#tasks", t("Tasks")]} />
      <p class="dim">
        {t("The trash only hides photos. The files stay on the storage until somebody deletes them there for good.")}{" "}
        {t("Afterwards, an import from Google Photos or iCloud does not bring them back.")}
      </p>
      {notice && (
        <p role="status" class="message">
          {notice.text}
          {notice.undo && (
            <button type="button" disabled={busy} onClick={notice.undo}>
              {t("Undo")}
            </button>
          )}
        </p>
      )}

      <h2>{t("Exact duplicates")}</h2>
      {data && (
        <p class="dim">
          {summary(data.duplicates, t("No duplicates found."), t("present more than once"))}
        </p>
      )}
      <TidyAll groups={groups} {...common} />
      {groups.map((group) => {
        const [first] = group;
        if (!first) return null;
        return (
          <Group key={keyOf(group)} group={group} {...common}>
            <Tile url={tiles.get(first.id)} rotation={edits.get(keepOf(group)).rotation} />
          </Group>
        );
      })}

      <h2>{t("Other versions")}</h2>
      <p class="dim">
        {t("The same photo in another file, for example smaller or converted. The best version comes first.")}
      </p>
      {data && (
        <p class="dim">
          {summary(data.versions, t("No other versions found."), t("present in several versions"))}
        </p>
      )}
      <TidyAll groups={versions} {...common} />
      {versions.map((group) => (
        <Group
          key={keyOf(group)}
          group={group}
          {...common}
          detail={detailOf}
          tile={({ id }) => <Tile url={tiles.get(id)} rotation={edits.get(id).rotation} />}
          onKeepAll={keepAll}
          onCompare={setComparing}
        />
      ))}

      {comparing && (
        <Comparison
          group={comparing}
          kept={keepOf(comparing)}
          onKeep={(id) => {
            setKept((old) => ({ ...old, [keyOf(comparing)]: id }));
            setComparing(null);
          }}
          onClose={() => setComparing(null)}
        />
      )}

      <h2>{t("Sort out")}</h2>
      <p class="dim">
        {t("Suggestions that you look through one by one. Nothing happens on its own.")}
      </p>
      <p class="choices">
        {REVIEWS.map(([kind, title]) => (
          <a key={kind} class="button" href={reviewAddress(kind)}>
            {title}
            {data && ` (${number.format(data.review[kind])})`}
          </a>
        ))}
      </p>

      <h2 ref={trash}>{t("Trash")}</h2>
      {data && data.trash.total === 0 && <p class="dim">{t("The trash is empty.")}</p>}
      {data && data.trash.total > data.trash.photos.length && (
        <p class="dim">
          {count(data.trash.total, t("photo"), t("photos"))}{t(", the latest")} {data.trash.photos.length} {t("are shown.")}
        </p>
      )}
      <EmptyTrash areas={areas} state={data ? state : undefined} total={data?.trash.total ?? 0} />
      <ul>
        {data?.trash.photos.map((copy) => (
          <li key={copy.id}>
            <Tile url={tiles.get(copy.id)} rotation={0} />
            <span>
              {takenAt(copy.takenAt)}
              <small class="dim">
                <CopyName copy={copy} detail={t("In the trash since {date}", { date: day(copy.trashedAt) })} />
              </small>
            </span>
            <button type="button" disabled={busy} onClick={() => void save([[copy.id, "trash", 0]], "", [])}>
              {t("Restore")}
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}

interface ComparisonProps {
  group: Version[];
  kept: string;
  onKeep: (id: string) => void;
  onClose: () => void;
}

/** The chosen version next to another one. With more than two, one after the other. */
function Comparison({ group, kept, onKeep, onClose }: ComparisonProps) {
  const [chosen] = useState(kept);
  const others = group.filter(({ id }) => id !== chosen);
  const [index, setIndex] = useState(0);
  const first = group.find(({ id }) => id === chosen);
  const second = others[index];
  if (!first || !second) return null;
  return (
    <Compare
      items={[first, second].map((copy) => ({
        photo: [copy.id, copy.takenAt, "000000", 0, copy.width, copy.height, null, null, 0, 0, 0],
        title: copy.name,
        detail: detailOf(copy),
      }))}
      keep={t("Choose this one")}
      onKeep={onKeep}
      onNext={others.length > 1 ? () => setIndex((index + 1) % others.length) : undefined}
      onClose={onClose}
    />
  );
}

function detailOf({ width, height, size }: Version): string {
  return `${number.format(width)} × ${number.format(height)}, ${fileSize(size)}`;
}

interface Choice<T extends Copy> {
  busy: boolean;
  keepOf: (group: Copy[]) => string;
  onKeep: (group: Copy[], id: string) => void;
  onTidy: (groups: T[][]) => void;
}

function TidyAll<T extends Copy>({ groups, busy, onTidy }: Choice<T> & { groups: T[][] }) {
  if (groups.length < 2) return null;
  return (
    <button type="button" class="primary" disabled={busy} onClick={() => onTidy(groups)}>
      {t("Accept all suggestions")}
    </button>
  );
}

interface GroupProps<T extends Copy> extends Choice<T> {
  group: T[];
  /** One picture for the whole group, if all look the same */
  children?: ComponentChildren;
  tile?: (copy: T) => ComponentChildren;
  detail?: (copy: T) => string;
  onKeepAll?: (group: T[]) => void;
  onCompare?: (group: T[]) => void;
}

/** Files of one picture. One of them is chosen to stay. */
function Group<T extends Copy>({ group, children, tile, detail, ...choice }: GroupProps<T>) {
  const { busy, keepOf, onKeep, onTidy, onKeepAll, onCompare } = choice;
  const others = group.length - 1;
  return (
    <fieldset>
      <legend>{group[0] && takenAt(group[0].takenAt)}</legend>
      {children}
      <div>
        {group.map((copy) => (
          <label key={copy.id}>
            <input
              type="radio"
              name={keyOf(group)}
              checked={copy.id === keepOf(group)}
              onChange={() => onKeep(group, copy.id)}
            />
            {tile?.(copy)}
            <CopyName copy={copy} detail={detail?.(copy)} />
          </label>
        ))}
        <p class="choices">
          {onCompare && (
            <button type="button" disabled={busy} onClick={() => onCompare(group)}>
              {t("Compare")}
            </button>
          )}
          <button type="button" disabled={busy} onClick={() => onTidy([group])}>
            {others === 1 ? t("Move the other to trash") : t("Move {others} others to trash", { others })}
          </button>
          {onKeepAll && (
            <button type="button" disabled={busy} onClick={() => onKeepAll(group)}>
              {others === 1 ? t("Keep both") : t("Keep all")}
            </button>
          )}
        </p>
      </div>
    </fieldset>
  );
}

function summary(
  { total, groups }: { total: number; groups: unknown[] },
  none: string,
  what: string,
): string {
  if (!total) return none;
  const shown = total > groups.length ? t(" The first {count} are shown.", { count: groups.length }) : "";
  const all = count(total, t("photo is"), t("photos are"));
  return t("{all} {what}.{shown} The chosen file is kept.", { all, what, shown });
}

/** Photo numbers never change, so the smallest one names a group in any order. */
function keyOf(group: Copy[]): string {
  return group.reduce((least, { id }) => (id < least ? id : least), group[0]?.id ?? "");
}

type Decision = [photo: string, field: EditField, value: 0 | 1];

/** Whether all were saved. The service refuses to hide the last copy of a photo. */
async function saveAll(edits: Edits, changes: Decision[]): Promise<boolean> {
  const results = await Promise.allSettled(changes.map((change) => edits.change(...change)));
  return results.every(({ status }) => status === "fulfilled");
}

function CopyName({ copy, detail }: { copy: Copy; detail?: string | undefined }) {
  return (
    <span class="path">
      {copy.name}
      <small class="dim">{copy.folder || t("Top folder")}</small>
      {detail && <small class="dim">{detail}</small>}
    </span>
  );
}

function Tile({ url, rotation }: { url: string | undefined; rotation: number }) {
  return (
    <span class="tile">
      {url && <img src={url} alt="" style={{ transform: `rotate(${rotation}deg)` }} />}
    </span>
  );
}

/** Tiles of the first copy of each group, of all versions and of the trash, by photo number. */
function useTiles(data: Cleanup | null): Map<string, string> {
  const [tiles, setTiles] = useState(new Map<string, string>());
  useEffect(() => {
    if (!data) return;
    const controller = new AbortController();
    const urls = new Map<string, string>();
    const ids = [
      ...data.duplicates.groups.flatMap(([first]) => (first ? [first.id] : [])),
      ...data.versions.groups.flatMap((group) => group.map(({ id }) => id)),
      ...data.trash.photos.map(({ id }) => id),
    ];
    async function load(run: string) {
      for (let start = 0; start < ids.length; start += PACK_SIZE) {
        const part = ids.slice(start, start + PACK_SIZE);
        const pack = unpack(await api.tiles(run, part, controller.signal));
        if (controller.signal.aborted) return;
        pack.forEach((tile, index) => {
          const id = part[index];
          if (tile && id) urls.set(id, URL.createObjectURL(tile));
        });
        setTiles(new Map(urls));
      }
    }
    // Without tiles the page still works. A new state loads them again.
    load(data.run).catch(() => {});
    return () => {
      controller.abort();
      for (const url of urls.values()) URL.revokeObjectURL(url);
    };
  }, [data]);
  return tiles;
}
