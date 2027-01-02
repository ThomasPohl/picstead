import { STORED, forget } from "./stored";

/** Typed access to the Picstead service. */

export interface Overview {
  user: string;
  /** Whether this account may manage Picstead */
  admin: boolean;
  areas: {
    id: string;
    name: string;
    /** Who else sees it */
    others: string[];
    images: number;
    videos: number;
  }[];
  /** Months such as "2027-08" with their number of photos, newest first */
  months: [month: string, count: number][];
  /** Whether the nightly run looks for people */
  faces: boolean;
  /** Whether it reads meters and this account wants to see them */
  meters: boolean;
  /** Whether it reads meters at all */
  metersOffered: boolean;
  /** Whether this account may change anything about photos */
  edits: boolean;
  /** Whether this account may delete photos. Never without `edits` */
  deletes: boolean;
  /** Whether exports from a cloud may be imported into one of the areas */
  imports: boolean;
  /** The copy of everything entered by hand. null if none is set up. */
  logCopy: { at: string | null; failed: boolean } | null;
  /** The latest backup of the photos. null if Picstead does not know how to find out. */
  backup: { at: string | null; late: boolean } | null;
  /** Whether this account may share albums by link */
  sharing: boolean;
  /** Whether phones can get notifications */
  notifications: boolean;
  /** No run has finished for days. */
  runLate: boolean;
  /**
   * null until the first nightly run has finished. The id changes whenever photos appear or
   * disappear, also through the trash.
   */
  /** When this was loaded, if it comes from the device because the service cannot be reached */
  stored: string | null;
  run: { id: string; finished_at: string; state: "ok" | "partial" | "failed" } | null;
}

/** A part of the review of a year: a trip, a month, or photos without a known month */
export type YearChapter = ({ month: string | null } | Pick<Trip, "first" | "last" | "kind" | "stops">) & {
  photos: Photo[];
  /** Which of them are suggested */
  chosen: string[];
};

export interface Yearbook {
  run: string;
  chapters: YearChapter[];
}

/** A link to an album for people without an account */
export interface SharedLink {
  id: string;
  album: string;
  name: string;
  user: string;
  until: string;
  password: boolean;
  details: boolean;
  address: string;
}

export interface NewLink {
  id: string;
  album: string;
  days: number;
  password: string | null;
  details: boolean;
}

export type NotificationKind = "run" | "backup" | "memories";

/** For this device */
export interface Notifications {
  /** The browser only accepts notifications that are signed with it. */
  key: string;
  offered: NotificationKind[];
  /** null if they are switched off */
  kinds: NotificationKind[] | null;
}

export interface PushDevice {
  address: string;
  p256dh: string;
  auth: string;
  kinds: NotificationKind[];
  language: string;
}

/** Month and time of photos without a known date. Comes after all others. */
export const UNDATED = "0000-00";

/** Color is null if there is no preview, for example of damaged photos. */
export type Photo = [
  id: string,
  /** As precise as its source, or UNDATED */
  takenAt: string,
  color: string | null,
  isVideo: 0 | 1,
  width: number | null,
  height: number | null,
  place: string | null,
  /** Length of a video in seconds */
  duration: number | null,
  /** Number of photos in the stack below this one. 0 without a stack and outside the timeline. */
  stack: number,
  /** Has a short video, see liveUrl */
  isLive: 0 | 1,
  /** The place is a guess from other photos. */
  isPlaceEstimated: 0 | 1,
];

export interface Year {
  run: string;
  /** Newest first */
  photos: Photo[];
  /** Versions of the tile packs by month */
  packs: Record<string, string[]>;
}

/** All of them have to match. Empty values are ignored. */
export interface Criteria {
  /** Free text: dates, places, folder names */
  q: string;
  area: string;
  camera: string;
  media: "" | "image" | "video";
  /** Photos without a known place or date, with a guessed place, or whose sources name very different dates */
  unknown: "" | "place" | "guess" | "date" | "conflict";
  /** Number of an album */
  album: string;
  /** Exactly this tag, in any case */
  tag: string;
  /** Exactly this name, in any case */
  person: string;
  /** Who took the photos */
  by: string;
  /** Part of the map: west, south, east and north in degrees */
  box: string;
  /** First and last day, such as "2027-07-01" */
  first: string;
  last: string;
}

/** Photos taken within about a kilometer, with the newest one */
export type Position = [longitude: number, latitude: number, count: number, photo: string];

export interface SearchResult {
  run: string;
  /** Number of all matches. There may be fewer photos than that. */
  total: number;
  /** Newest first */
  photos: Photo[];
}

/** A folder with a name */
export interface Album {
  id: string;
  name: string;
  area: string;
  /** null for albums made by hand */
  folder: string | null;
  /** Only as precise as known, for example "2027-08" */
  date: string | null;
  photos: number;
  /** The photo to show for it, or null if the album is empty */
  cover: string | null;
  /** Made by hand, so it can be changed */
  own: boolean;
}

/** For an album made by hand. Its number are 32 random hexadecimal digits. */
export interface AlbumChange {
  id: string;
  action: "create" | "rename" | "add" | "remove" | "delete" | "restore";
  name?: string;
  /** At most MOST_PHOTOS */
  photos?: string[];
}

/** Similar faces without a name */
export interface FaceGroup {
  photos: number;
  /** The best ones */
  faces: string[];
  /** Names of people that look similar */
  similar: string[];
}

export interface PeopleResult {
  enabled: boolean;
  /** Those with the most photos first */
  people: { name: string; photos: number; face: string }[];
  /** Number of all groups */
  total: number;
  /** The largest ones */
  groups: FaceGroup[];
}

export type PeopleRequest =
  /** null for a name says that this is nobody to remember. */
  | { faces: string[]; whole: boolean; name: string | null }
  | { person: string; name: string }
  /** These photos do not show the person. */
  | { person: string; photos: string[] }
  /** The number of an earlier request */
  | { undo: string };

export interface CameraOwner {
  name: string;
  /** Days, both included. null: no limit */
  since: string | null;
  until: string | null;
}

export interface Camera {
  camera: string;
  photos: number;
  /** Years of the first and last photo */
  first: string | null;
  last: string | null;
  owners: CameraOwner[];
}

/** What an AI program may see, and what it has asked */
export interface Access {
  id: string;
  name: string;
  areas: string[];
  createdAt: string;
  lastUsed: string | null;
  uses: { at: string; tool: string; arguments: string; photos: number }[];
}

export interface AccessList {
  /** null if access for programs is switched off */
  address: string | null;
  access: Access[];
  /** Areas with several members */
  shared: string[];
}

export interface Town {
  id: number;
  name: string;
  country: string;
  /** A large town close by, if there are several with this name */
  near: string | null;
}

/** A place that the list of towns does not know */
export type NewPlace = { name: string } & (
  | { near: number }
  /** With a radius in meters it also counts for photos taken around it. */
  | { latitude: number; longitude: number; radius?: number }
);
/** A place that somebody has named, see backend/service/locations.py */
export interface OwnPlace {
  id: number;
  name: string;
  /** The town around it, maybe empty */
  near: string;
  country: string;
  /** In meters. Photos taken around it have the place too. null: only chosen photos */
  radius: number | null;
  /** The areas in which it counts, as far as this account sees them */
  areas: string[];
  photos: number;
}

export type PlaceRequest =
  | { photos: string[]; town: number | null }
  | { photos: string[]; new: NewPlace }
  | { undo: string };
/** null shows the caption of the file again. */
export type CaptionRequest = { photo: string; text: string | null } | { undo: string };
/** An entry of null says that the photo shows no meter. */
export type MeterRequest = { photo: string; entry: MeterEntry | null } | { undo: string };
export type PhotographerRequest = { photos: string[]; name: string | null } | { undo: string };
export type CameraRequest = { camera: string; owners: CameraOwner[] } | { undo: string };

/** What may name the date of a photo */
export type TakenSource = "exif" | "video" | "filename" | "container" | "export" | "folder" | "file";

/** How to change dates. At most MOST_PHOTOS in one request. */
export type DateRequest =
  /** "2005-08-14T15:30:00" or less precise. "2005-00" is the year alone. */
  | { photos: string[]; value: string }
  | { photos: string[]; source: TakenSource }
  /** Later by this many minutes. Photos without a time stay as they are. */
  | { photos: string[]; shift: number }
  | { photos: string[]; reset: true }
  /** The number of an earlier request */
  | { undo: string };

/** For one request that changes many photos */
export const MOST_PHOTOS = 500;

/** All photos of a stack */
export interface StackResult {
  run: string;
  /** null if the photo stands alone */
  cover: string | null;
  /** Newest first */
  photos: Photo[];
}

export interface Edit {
  favorite: number;
  /** Clockwise in degrees, in addition to what the photo itself says */
  rotation: number;
}

/**
 * "distinct" says that a photo is no other version of a similar one. "keep" ends suggestions to sort out a photo. "cover" and "split" correct stacks, see
 * backend/service/stacks.py.
 */
export type EditField = keyof Edit | "trash" | "cover" | "split" | "keep" | "distinct";

export interface Change {
  /** 32 random hexadecimal digits */
  id: string;
  photo: string;
  field: EditField;
  value: number;
  /** Needed to hide a photo without another copy */
  last_copy?: boolean;
}

export type Box = [left: number, top: number, width: number, height: number];

/** Everything known about a photo */
/** A group of similar faces from the nightly run. Its number only lasts until the next run. */
export interface RawGroup {
  number: number;
  name: string | null;
  photos: number;
}

export interface RawFace {
  id: string;
  name: string | null;
  /** Also set without a name if somebody said that this is nobody to remember */
  namedBy: "face" | "group" | "learned" | null;
  /** In percent of the photo as it is without turning it by hand */
  box: Box;
  score: number;
  /** Longer edge in pixels */
  size: number;
  group: RawGroup | null;
  /** Average similarity to the other faces of the group */
  likeness: number | null;
  near: (RawGroup & { likeness: number })[];
}

/** For the expert mode, see raw-data.tsx */
export interface RawData {
  /** null if the nightly run does not search for faces. `found` goes from left to right. */
  faces: { model: string; same: number; found: RawFace[] } | null;
}

export interface Info {
  area: string;
  /** Where the file lies, if somebody moved the photo to another area */
  home: string | null;
  /** Empty for the top folder of the area */
  folder: string;
  name: string;
  size: number;
  width: number | null;
  height: number | null;
  duration: number | null;
  place: string | null;
  country: string | null;
  /** The place is a guess from other photos. */
  estimated: boolean;
  /** Somebody entered the place. */
  placeByHand: boolean;
  /** Somebody made this place. `placeNear` is the town around it. */
  placeOwn: boolean;
  placeNear: string | null;
  /** It comes from an own place around the position. */
  placeNearby: boolean;
  /** Which of the claims about the time counts */
  takenSource: string | null;
  albums: { id: string; name: string }[];
  tags: string[];
  /** What the nightly run has recognized */
  contents: string[];
  /** From left to right */
  faces: {
    id: string;
    name: string | null;
    /** In percent of the photo as it is without turning it by hand */
    box: Box;
    /** A name should count for all similar faces. */
    whole: boolean;
    /** Number of other photos with similar faces */
    others: number;
  }[];
  /** Entered for this photo, for the camera, or named in the file */
  photographer: { name: string; source: "hand" | "camera" | "exif" } | null;
  /** What somebody wrote about the photo, here or in the file */
  caption: { text: string; hand: boolean } | null;
  /** What the photo shows if it is one of a meter */
  reading: Reading | null;
  /** Whether the nightly run reads meters */
  meters: boolean;
  claims: Claim[];
  /** Section, name and value of everything in the file. null if nobody has looked yet */
  metadata: [section: string, name: string, value: string][] | null;
}

/** Numbers of photos in an area for which something is missing */
/** Where photos would go if they were sorted into folders */
export interface Sorting {
  run: string;
  photos: number;
  /** Number of targets. Only the latest are listed. */
  total: number;
  targets: {
    /** The area with the files now, and the one where they would go */
    source: string;
    area: string;
    folder: string;
    reason: "album" | "year" | "date" | "area";
    photos: number;
    /** The folders with most of these photos, of all `sources` */
    from: string[];
    sources: number;
    covers: string[];
  }[];
  /** Photos that stay, by reason */
  stays: Partial<Record<"event" | "named" | "sorted" | "undated", number>>;
  /** Files that would get another name */
  renamed: number;
  /** Event folders that are not in the folder of their year */
  outside: number;
  /** Folders with a name. Their photos stay unless somebody releases the folder. Most photos first */
  named: { id: string; area: string; folder: string; photos: number }[];
  /** Areas whose files may be moved. The digest stands for exactly this preview. */
  open: Record<string, { photos: number; digest: string }>;
  /** The same for photos that belong to another area than their files */
  between: { area: string; to: string; photos: number; digest: string }[];
  /** The latest first */
  requests: SortRequest[];
}

export interface SortRequest {
  id: string;
  at: string;
  user: string;
  area: string;
  /** The same area or another one */
  to: string;
  action: "sort" | "undo";
  files: number;
  /** null while the run has not done it yet */
  finished: string | null;
  blocked: "read-only" | "unreachable" | "locked" | "full" | null;
  moved: number;
  /** Files that stay, by reason */
  problems: Record<string, number>;
  canUndo: boolean;
}

/** Somebody confirmed to delete files for good. */
export interface TrashRequest
  extends Pick<SortRequest, "id" | "at" | "user" | "area" | "files" | "finished" | "blocked" | "problems"> {
  deleted: number;
}

export type ImportResult =
  | "new"
  | "better"
  | "known"
  | "version"
  | "repeated"
  | "companion"
  | "deleted"
  | "unreadable"
  | "imported";

/** An export from a cloud and what it would add to an area */
export interface ImportExport {
  area: string;
  name: string;
  total: number;
  checked: number;
  /** Archives that nobody has unpacked */
  packed: number;
  /** Files in other formats, which are not copied, by their ending */
  unknown: Record<string, number>;
  /** Stands for exactly these results. Empty if there is nothing to copy, or not yet. */
  digest: string;
  results: Partial<Record<ImportResult, { files: number; size: number }>>;
}

export interface ImportRequest
  extends Pick<SortRequest, "id" | "at" | "user" | "area" | "finished" | "blocked" | "problems"> {
  export: string;
  withdrawn: boolean;
  /** null if the run has not seen it yet */
  files: number | null;
  copied: number;
}

export interface Imports {
  /** Areas where the configuration allows it */
  areas: string[];
  exports: ImportExport[];
  requests: ImportRequest[];
}

export interface Trash {
  /** Before that, nobody can delete a photo. */
  days: number;
  /** By area. Those where the configuration allows no deleting are missing. */
  open: Record<
    string,
    {
      photos: number;
      /** In bytes */
      size: number;
      /** Photos without another identical file */
      last: number;
      digest: string;
      /** Photos that are not in the trash for long enough */
      later: number;
    }
  >;
  requests: TrashRequest[];
}

export interface Gaps {
  id: string;
  total: number;
  undated: number;
  placeless: number;
  /** The place is a guess from other photos. */
  guessed: number;
  /** Different sources name different dates. */
  conflicts: number;
  /** Identical files, without the first one of each */
  copies: number;
  unreadable: number;
}

export type MeterKind = "power" | "gas" | "water";

/** What a person enters for a photo of a meter */
export interface MeterEntry {
  kind: MeterKind;
  /** With a point: "24315.80" */
  value: string;
  /** Which of its numbers an electricity meter shows: "1.8.0" */
  register: string | null;
  /** The number of the meter itself */
  meter: string | null;
}

/** null for everything that could not be read */
export interface Reading {
  kind: MeterKind | null;
  value: string | null;
  register: string | null;
  meter: string | null;
  sure: boolean;
  /** Somebody entered it. */
  hand: boolean;
}

export type PhotoReading = Reading & { photo: Photo };

/** Readings of the same meter, the oldest first */
export interface MeterSeries {
  kind: MeterKind;
  meter: string | null;
  register: string | null;
  /** `fits` is false if the value is lower than an earlier one or higher than a later one. */
  readings: (PhotoReading & { value: string; fits: boolean })[];
}

export interface Meters {
  run: string;
  enabled: boolean;
  /** Not in the timeline of this account */
  hidden: boolean;
  series: MeterSeries[];
  /** Photos that need an entry */
  unread: PhotoReading[];
}

/** What one source says. Several sources may contradict each other. */
export interface Claim {
  field: string;
  source: string;
  value: string;
}

/** One of several identical files */
export interface Copy {
  id: string;
  takenAt: string;
  /** Empty for the top folder of the area */
  folder: string;
  name: string;
  /** Only known for versions */
  favorite?: boolean;
}

/** The same picture in another file, for example a smaller one */
export interface Version extends Copy {
  width: number;
  height: number;
  size: number;
}

export interface Cleanup {
  run: string;
  /** In each group, the copy worth keeping comes first. */
  duplicates: { total: number; groups: Copy[][] };
  /** In each group, the best version comes first. */
  versions: { total: number; groups: Version[][] };
  trash: { total: number; photos: (Copy & { trashedAt: string })[] };
  /** Number of suggestions */
  review: Record<ReviewKind, number>;
  /** Photos whose sources name different dates */
  dates: number;
  /** Exports from a cloud with something new that nobody has confirmed yet */
  imports: number;
}

export interface DateRule {
  area: string;
  prefer: TakenSource;
  over: TakenSource;
}

/** Photos from the same folder and camera whose sources contradict each other in the same way */
export interface DateConflict {
  area: string;
  folder: string;
  camera: string | null;
  /** The one that counts until somebody decides */
  source: TakenSource;
  /** Those that contradict it */
  against: TakenSource[];
  /** The earliest and the latest date that each source names */
  choices: { source: TakenSource; first: string; last: string }[];
  photos: string[];
  covers: string[];
}

export interface DateConflicts {
  run: string;
  total: number;
  groups: DateConflict[];
  /** Number of further groups */
  more: number;
  rules: DateRule[];
}

export type ReviewKind = "screenshots" | "blurry";

export interface Device {
  id: string;
  device: string;
  created_at: string;
  last_seen: string;
  current: boolean;
}

/** A suggestion for an album, see backend/service/trips.py */
export interface Trip {
  id: string;
  area: string;
  /** Days such as "2027-07-01" */
  first: string;
  last: string;
  kind: "cruise" | "tour" | "stay";
  stops: [town: string, country: string][];
  photos: number;
  covers: string[];
}

/** For the first page, see backend/service/highlights.py. Trips have the last four values. */
export interface Theme {
  /** Such as "word:Strand" */
  theme: string;
  first?: string;
  last?: string;
  kind?: Trip["kind"];
  stops?: Trip["stops"];
}

export interface AreaSettings {
  name: string;
  path: string;
  members: string[];
}

export interface Account {
  name: string;
  admin: boolean;
  /** Whether this person sees meter readings */
  meters: boolean;
  /** Whether this person may change anything about photos */
  edits: boolean;
  /** Whether this person may delete photos. Only counts together with `edits` */
  deletes: boolean;
  lastSeen: string | null;
}

export interface Admin {
  users: Account[];
  /** `mine`: this account may change it. */
  areas: (AreaSettings & { id: string; mine: boolean })[];
  /** Whether the configuration allows to change areas here */
  editable: boolean;
  /** Whether the nightly run reads meters */
  meters: boolean;
  /** Folders that may contain areas */
  roots: string[];
  canStart: boolean;
  /** Seconds left for changes without entering the password again */
  unlocked: number;
  restoreTest: RestoreTest | null;
}

/** The latest comparison of files from a backup with the library */
export interface RestoreTest {
  at: string;
  passed: boolean;
  files: number;
  bytes: number;
  same: number;
  different: number;
  unreadable: number;
  unknown: number;
  missing: number;
  areas: string[];
}

export interface Folders {
  path: string;
  folders: { path: string; name: string; open: boolean }[];
}

export interface RunState {
  running: {
    step?: string;
    area?: string | null;
    done?: number;
    total?: number;
    since?: string;
  } | null;
  request: "waiting" | "stuck" | null;
  runs: { started_at: string; finished_at: string; state: "ok" | "partial" | "failed" }[];
  /** Without a text, it is about an area of somebody else. */
  messages: { at: string; level: string; text: string | null }[];
  changes: { at: string; user: string; action: string; detail: string }[];
}

/** Status 0 means that the service could not be reached. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly retryAfter = 0,
    /** Short reason, only for managing Picstead */
    readonly code = "",
  ) {
    super(`Request failed with status ${status}`);
  }
}

async function request(
  method: string,
  path: string,
  { body, signal }: { body?: unknown; signal?: AbortSignal } = {},
): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method,
      // The service refuses changes without this header, see backend/service/app.py.
      headers: { "X-Picstead": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
      ...(signal ? { signal } : {}),
    });
  } catch {
    throw new ApiError(0);
  }
  if (!response.ok) {
    const wait = Number(response.headers.get("Retry-After")) || 0;
    const detail = await response.json().then(
      (body) => body?.detail,
      () => "",
    );
    throw new ApiError(response.status, wait, typeof detail === "string" ? detail : "");
  }
  return response;
}

/** A square picture of a face */
export function faceUrl(id: string): string {
  return `/api/faces/${encodeURIComponent(id)}`;
}

export function previewUrl([id]: Photo): string {
  return `/api/photos/${encodeURIComponent(id)}/preview`;
}

/** All pixels of a photo, or a video */
/** The video of a Live Photo */
export function liveUrl([id]: Photo): string {
  return `/api/photos/${encodeURIComponent(id)}/live`;
}

export function originalUrl([id]: Photo): string {
  return `/api/photos/${encodeURIComponent(id)}/original`;
}

/** Which preview of sorting: `release` has the numbers of named folders to sort as well. */
export const sortingQuery = (years: boolean, release: readonly string[]): string =>
  new URLSearchParams([["years", String(years)], ...release.map((id) => ["release", id])]).toString();

export const api = {
  signIn: async (name: string, password: string): Promise<void> => {
    await request("POST", "session", { body: { name, password } });
    await forget();
  },
  signOut: async (): Promise<void> => {
    await request("DELETE", "session");
    await forget();
  },
  overview: async (): Promise<Overview> => {
    const answer = await request("GET", "overview");
    return { ...(await answer.json()), stored: answer.headers.get(STORED) };
  },
  year: async (year: string, signal: AbortSignal): Promise<Year> =>
    (await request("GET", `years/${year}`, { signal })).json(),
  pack: async (
    month: string,
    number: number,
    version: string,
    signal: AbortSignal,
  ): Promise<ArrayBuffer> =>
    (await request("GET", `packs/${month}/${number}/${version}`, { signal })).arrayBuffer(),
  /** `criteria` as the parameters of an address */
  search: async (criteria: string, signal: AbortSignal): Promise<SearchResult & { album?: Album | null }> =>
    (await request("GET", `search?${criteria}`, { signal })).json(),
  tiles: async (run: string, ids: string[], signal: AbortSignal): Promise<ArrayBuffer> =>
    (await request("GET", `tiles/${run}?ids=${ids.join(",")}`, { signal })).arrayBuffer(),
  positions: async (): Promise<{ run: string; positions: Position[] }> =>
    (await request("GET", "positions")).json(),
  /** The latest first */
  albums: async (): Promise<{ run: string; albums: Album[] }> =>
    (await request("GET", "albums")).json(),
  /** Towns and cameras with photos, the most frequent ones first, and all tags by name */
  suggestions: async (): Promise<{ places: string[]; cameras: string[]; tags: string[]; people: string[]; photographers: string[]; contents: string[] }> =>
    (await request("GET", "suggestions")).json(),
  /** Only photos with changes and only values other than 0 */
  edits: async (): Promise<Record<string, Partial<Edit>>> =>
    (await request("GET", "edits")).json(),
  change: async (change: Change): Promise<void> => {
    await request("POST", "changes", { body: change });
  },
  /** The same change for many photos. Even the last copy may go to the trash. */
  changeMany: async (change: Omit<Change, "photo"> & { photos: string[] }): Promise<void> => {
    await request("POST", "changes/many", { body: change });
  },
  people: async (): Promise<PeopleResult> => (await request("GET", "people")).json(),
  /** All faces of a person, similar ones next to each other */
  facesOf: async (name: string): Promise<string[]> =>
    (await request("GET", `people/faces?name=${encodeURIComponent(name)}`)).json(),
  changePeople: async (change: { id: string } & PeopleRequest): Promise<void> => {
    await request("POST", "people", { body: change });
  },
  changePhotographer: async (change: { id: string } & PhotographerRequest): Promise<void> => {
    await request("POST", "photographers", { body: change });
  },
  access: async (): Promise<AccessList> => (await request("GET", "access")).json(),
  /** Returns the token, which cannot be shown again. */
  addAccess: async (name: string, areas: string[]): Promise<string> =>
    (await (await request("POST", "access", { body: { name, areas } })).json()).token,
  changePassword: async (current: string, password: string): Promise<void> => {
    await request("POST", "password", { body: { current, new: password } });
  },
  changeAccount: async (change: { meters: boolean }): Promise<void> => {
    await request("PUT", "account", { body: change });
  },
  sharedLinks: async (): Promise<SharedLink[]> => (await request("GET", "shares")).json(),
  addSharedLink: async (link: NewLink): Promise<void> => void (await request("POST", "shares", { body: link })),
  endSharedLink: async (id: string): Promise<void> => void (await request("DELETE", `shares/${id}`)),
  notifications: async (): Promise<Notifications> => (await request("GET", "notifications")).json(),
  switchNotificationsOn: async (device: PushDevice): Promise<void> =>
    void (await request("PUT", "notifications", { body: device })),
  switchNotificationsOff: async (): Promise<void> => void (await request("DELETE", "notifications")),
  testNotification: async (): Promise<void> => void (await request("POST", "notifications/test")),
  admin: async (): Promise<Admin> => (await request("GET", "admin")).json(),
  unlock: async (password: string): Promise<void> => {
    await request("POST", "admin/unlock", { body: { password } });
  },
  addUser: async (user: { name: string; password: string; admin: boolean; edits: boolean; deletes: boolean }): Promise<void> => {
    await request("POST", "admin/users", { body: user });
  },
  changeUser: async (
    name: string,
    change: { password?: string; admin?: boolean; meters?: boolean; edits?: boolean; deletes?: boolean },
  ): Promise<void> => {
    await request("PUT", `admin/users/${encodeURIComponent(name)}`, { body: change });
  },
  removeUser: async (name: string): Promise<void> => {
    await request("DELETE", `admin/users/${encodeURIComponent(name)}`);
  },
  folders: async (path: string): Promise<Folders> =>
    (await request("GET", `admin/folders?path=${encodeURIComponent(path)}`)).json(),
  /** Without a number, the area is new. */
  saveArea: async (id: string | null, area: AreaSettings): Promise<void> => {
    await request(id ? "PUT" : "POST", id ? `admin/areas/${id}` : "admin/areas", { body: area });
  },
  removeArea: async (id: string): Promise<void> => {
    await request("DELETE", `admin/areas/${id}`);
  },
  runState: async (): Promise<RunState> => (await request("GET", "admin/run")).json(),
  startRun: async (): Promise<void> => {
    await request("POST", "admin/run");
  },
  endAccess: async (id: string): Promise<void> => {
    await request("DELETE", `access/${encodeURIComponent(id)}`);
  },
  towns: async (query: string): Promise<Town[]> =>
    (await request("GET", `towns?q=${encodeURIComponent(query)}`)).json(),
  /** Resolves to the number of photos that changed, copies included. */
  changeArea: async (
    change: { id: string } & ({ photos: string[]; area: string } | { undo: string }),
  ): Promise<number> =>
    (await (await request("POST", "areas", { body: change })).json()).changed,
  ownPlaces: async (): Promise<OwnPlace[]> => (await request("GET", "places/own")).json(),
  /** Without a name, the place is removed. */
  changeOwnPlace: async (
    place: number,
    change: { id: string } & Partial<Pick<OwnPlace, "name" | "radius" | "areas">>,
  ): Promise<void> => {
    await request("POST", `places/own/${place}`, { body: change });
  },
  changePlace: async (change: { id: string } & PlaceRequest): Promise<void> => {
    await request("POST", "places", { body: change });
  },
  /** Asks the run to move files as in the preview. Nothing moves before that. */
  sort: async (sort: {
    id: string;
    area: string;
    to: string;
    years: boolean;
    release: string[];
    digest: string;
    skip: string[];
  }): Promise<void> =>
    void (await request("POST", "sorting", { body: sort })),
  undoSorting: async (id: string, undo: { id: string }): Promise<void> =>
    void (await request("POST", `sorting/${encodeURIComponent(id)}/undo`, { body: undo })),
  /** Only while the request still waits */
  withdrawSorting: async (id: string): Promise<void> =>
    void (await request("DELETE", `sorting/${encodeURIComponent(id)}`)),
  sorting: async (years: boolean, release: readonly string[]): Promise<Sorting> =>
    (await request("GET", `sorting?${sortingQuery(years, release)}`)).json(),
  imports: async (): Promise<Imports> => (await request("GET", "imports")).json(),
  startImport: async (wish: { id: string; area: string; export: string; digest: string }): Promise<void> =>
    void (await request("POST", "imports", { body: wish })),
  stopImport: async (id: string): Promise<void> =>
    void (await request("DELETE", `imports/${encodeURIComponent(id)}`)),
  trash: async (): Promise<Trash> => (await request("GET", "trash")).json(),
  emptyTrash: async (trash: { id: string; area: string; digest: string }): Promise<void> =>
    void (await request("POST", "trash", { body: trash })),
  /** Only while the request still waits */
  keepTrash: async (id: string): Promise<void> =>
    void (await request("DELETE", `trash/${encodeURIComponent(id)}`)),
  gaps: async (): Promise<Gaps[]> => (await request("GET", "gaps")).json(),
  changeCaption: async (change: { id: string } & CaptionRequest): Promise<void> => {
    await request("POST", "captions", { body: change });
  },
  meters: async (): Promise<Meters> => (await request("GET", "meters")).json(),
  changeMeter: async (change: { id: string } & MeterRequest): Promise<void> => {
    await request("POST", "meters", { body: change });
  },
  cameras: async (): Promise<Camera[]> => (await request("GET", "cameras")).json(),
  changeCamera: async (change: { id: string } & CameraRequest): Promise<void> => {
    await request("POST", "cameras", { body: change });
  },
  /** Returns the photos that did not have the tag before, or did have it. */
  changeTag: async (change: {
    id: string;
    photos: string[];
    tag: string;
    present: boolean;
  }): Promise<string[]> =>
    (await (await request("POST", "tags", { body: change })).json()).changed,
  /** Returns the number of changed photos. */
  changeDates: async (change: { id: string } & DateRequest): Promise<number> =>
    (await (await request("POST", "dates", { body: change })).json()).changed,
  dateConflicts: async (): Promise<DateConflicts> => (await request("GET", "dates/conflicts")).json(),
  changeDateRule: async (rule: DateRule & { id: string; active: boolean }): Promise<void> => {
    await request("POST", "dates/rules", { body: rule });
  },
  trips: async (today: string): Promise<{ run: string; trips: Trip[] }> =>
    (await request("GET", `trips?today=${today}`)).json(),
  tripPhotos: async (trip: string): Promise<string[]> =>
    (await request("GET", `trips/${trip}`)).json(),
  refuseTrip: async (trip: string, answer: { id: string; refused: boolean }): Promise<void> => {
    await request("POST", `trips/${trip}`, { body: answer });
  },
  highlights: async (
    today: string,
    signal: AbortSignal,
  ): Promise<{ run: string; cards: (Theme & { photos: string[] })[] }> =>
    (await request("GET", `highlights?today=${today}`, { signal })).json(),
  collage: async (
    theme: string,
    seed: string,
    signal: AbortSignal,
  ): Promise<Theme & { photos: Photo[] }> =>
    (await request("GET", `collage?${new URLSearchParams({ theme, seed })}`, { signal })).json(),
  yearbook: async (year: string, photos: number, area: string, signal: AbortSignal): Promise<Yearbook> =>
    (
      await request("GET", `yearbook/${year}?${new URLSearchParams({ photos: String(photos), area })}`, { signal })
    ).json(),
  hiddenThemes: async (): Promise<string[]> => (await request("GET", "highlights/hidden")).json(),
  hideTheme: async (change: { id: string; theme: string; hidden: boolean }): Promise<void> => {
    await request("POST", "highlights/hidden", { body: change });
  },
  changeAlbum: async (album: string, change: AlbumChange): Promise<void> => {
    await request("POST", `albums/${album}`, { body: change });
  },
  /** The untouched file, a version that browsers can show, or the smaller preview */
  download: ([id]: Photo, kind: "file" | "original" | "preview", signal: AbortSignal): Promise<Response> =>
    request("GET", `photos/${encodeURIComponent(id)}/${kind}`, { signal }),
  info: async ([id]: Photo): Promise<Info> =>
    (await request("GET", `photos/${encodeURIComponent(id)}/info`)).json(),
  raw: async (photo: string): Promise<RawData> =>
    (await request("GET", `photos/${encodeURIComponent(photo)}/raw`)).json(),
  stack: async (photo: string): Promise<StackResult> =>
    (await request("GET", `photos/${encodeURIComponent(photo)}/stack`)).json(),
  /** One photo for each earlier year with photos of the same day */
  memories: async (
    today: string,
    signal: AbortSignal,
  ): Promise<{ run: string; years: { year: number; photo: string }[] }> =>
    (await request("GET", `memories?today=${today}`, { signal })).json(),
  /** Status 200 if an original or the video of a Live Photo can be shown. Asks for a single byte only. */
  originalStatus: async (url: string): Promise<number> => {
    try {
      const answer = await fetch(url, { headers: { Range: "bytes=0-0" } });
      return answer.ok ? 200 : answer.status;
    } catch {
      return 0;
    }
  },
  review: async (kind: ReviewKind): Promise<SearchResult> =>
    (await request("GET", `review/${kind}`)).json(),
  cleanup: async (): Promise<Cleanup> => (await request("GET", "cleanup")).json(),
  devices: async (): Promise<Device[]> => (await request("GET", "devices")).json(),
  revoke: async (id: string): Promise<void> => {
    await request("DELETE", `devices/${encodeURIComponent(id)}`);
  },
};
