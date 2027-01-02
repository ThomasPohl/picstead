# Architecture

```text
Originals ──read only*─▶ nightly run ──▶ main database, previews
    └──────read only──▶ service, for videos and deep zoom
                                                   │ complete copy
                                                   ▼
Web app ◀──HTTPS proxy──▶ service ◀──read only── published state
                             │
                             ▼
                    accounts and sessions
```

\* The run only moves files in areas that allow it, see [Sorting into folders](#sorting-into-folders). The same applies to [entries next to the photos](#entries-next-to-the-photos).

| Folder | Content |
| --- | --- |
| `backend/src/picstead/nightly` | Nightly run |
| `backend/src/picstead/service` | Service with sign-in |
| `backend/src/picstead/library.py` | Main database and published state |
| `backend/src/picstead/testdata.py` | Creates the folder for tests |
| `backend/src/picstead/previews.py` | Storage of the previews |
| `web` | Web app |
| `deploy` | Installation and service files for Linux, see [raspberry-pi.md](raspberry-pi.md) |

## Rules that the code relies on

- **Each database has exactly one writer.** The run writes the main database, the service writes accounts, sessions and changes by hand. Both can therefore run as separate users.
- **A new state applies completely or not at all.** The run stores a complete copy and then only replaces a reference. The service ignores a state from another version of Picstead until the next run.
- **Each photo has a fixed, random number.** It survives moving and renaming. Exact duplicates have the same fingerprint, but different numbers.
- **Each statement keeps its source.** For the time taken, EXIF or the local time in the video comes first, then file name (see `nightly/dates.py`), general time in the video file and folder name. The date of the file does not count, because it is often only the day of copying. Without any other statement, a photo has no date and comes at the end of the timeline under “Without date”. Differing values are kept in the table `claim`.
- **Areas are separate.** The service only hands out areas of which the account is a member. Folders of areas may not lie within each other, and links are not followed.
- **Images are foreign input.** They are opened in a process of their own. If it crashes or hangs, only this image is marked as unreadable.
- **If many photos are suddenly missing, the run stops for this area.** This protects against a folder that is not connected. Whoever has really removed the photos starts once with `--accept-missing`.

## Languages

Code, comments, addresses, commits and documentation are English. The app speaks English and German.

- **Texts:** In the code, each text is written as `t("English text")`. The German one is in `web/src/de.ts` under the same words, and the build fails if it is missing. `rich()` does the same for texts that contain elements. `i18n.ts` chooses the language: the choice on the page “Account”, otherwise the language of the browser.
- **Service:** It answers with codes, numbers and English messages for developers, never with texts for the page.
- **Exception:** The service worker has to be a single file, so `push-text.ts` contains the texts of notifications in both languages itself.
- **Names:** Contents, towns and countries have German names in the databases. They also serve as keys there and do not change. `web/src/names.ts` shows English ones, which `backend/tools/build_english_names.py` collects in `english.json`.
- **Search:** It understands dates and words in both languages, no matter which one the app speaks.
- **Old addresses:** The pages used to have German addresses. `web/src/addresses.ts` leads them to the new ones.

## Previews

For each photo and video, the run creates two JPEG files and an average color. It reads each original only once for this.

| Level | Size | Purpose |
| --- | --- | --- |
| Color | 6 characters in the index | Visible at once until the tile is there |
| Tile | 320 × 320 pixels | Timeline |
| Preview | at most 2016 pixels | Large view |
| Large version | all pixels, only for formats such as HEIC | Deep zoom, because many browsers do not know HEIC |

- The files are named after the fingerprint of the original. Moved photos are therefore not computed again, and exact duplicates share their preview.
- Previews contain no metadata, so no location either. Colors are converted to sRGB.
- After a complete run, the previews of deleted originals disappear.

## Timeline

1. `/api/overview` gives the number of photos for each month. This fixes the height of the whole timeline at once.
2. `/api/years/{year}` delivers number, time, color and dimensions of the photos of a year.
3. `/api/packs/{month}/{number}/{version}` delivers up to 100 tiles at once.

The service assembles the packs on request. The version follows from the content: The browser may keep a pack forever, and after a run it only loads changed months again. If the version does not fit any more, the service answers with 409, and the app gets the new state.

The app only draws the visible photos and cancels requests that are not needed any more after a jump.

## Navigation

Four tabs, at the bottom on phones and as a sidebar from a width of 900 pixels. `web/src/navigation.tsx` assigns each page to a tab.

- **Collections** contains everything to look at, for example albums and map. A new kind only needs an entry in `collections()`.
- **Tasks** contains everything to decide, for example duplicate photos. A new kind only needs an entry in `tasksIn()`. The number at the tab counts kinds, not photos, and is loaded once for each run, shortly after the timeline.

Whatever sticks to the edge of the screen allows for the space of the navigation with the CSS variables `--below` and `--beside`.

## Without a connection

A service worker keeps the app and the latest state on the device, see `web/src/offline.ts`. Without VPN or while the Pi is switched off, the timeline still opens with everything that the device had loaded before.

- **The service comes first.** The stored state only appears if the service does not answer, or only after four seconds. The app says so and tries again every 20 seconds.
- **Stored are** the app itself, the overview, opened years and favorites. Tiles and previews come from the cache of the browser. Search, albums and changes need a connection.
- **Signing out removes the state from the device,** and so does the service when it refuses a session. A lost device that never gets a connection again keeps it. Only the lock of the device protects against that.
- **After an update,** the app loads itself and the state again, so that both fit together.

## Speed

It is measured with 50,400 artificial entries without image files. Two rules are based on this:

- **Queries preselect first.** The views `visible` and `dated` have no index. Where possible, an inner query therefore looks up the numbers of the photos in the tables behind them.
- **Expensive answers stay in memory,** see `service/answers.py`. They are valid until a new run has finished or somebody changes something, and always only for the same areas.

## Large view

`/api/photos/{number}/preview` delivers the large preview. The browser asks each time whether it is still valid, and only loads it again after a change.

`gestures.ts` interprets fingers, mouse and trackpad, `zoom.ts` calculates. Both know nothing of the page and can be tested without a browser. The document only ever contains the shown photo and its neighbors.

## Slideshow

`slideshow-view.tsx` plays the photos of any timeline, so also those of an album, a trip or a search. `slideshow.ts` decides on the order. The next photo only appears when it is loaded. Videos play to their end, without sound unless somebody chose it, because browsers refuse sound without a tap. Where browsers support it, the show uses the whole screen and keeps it on. Order and time are stored on the device.

## Originals

`/api/photos/{number}/file` delivers the original file unchanged and with its name. For sharing, however, the device itself creates a new JPEG version, see `export.ts`: rotated as in the app, with the valid date, but without location and camera. If the original cannot be reached, it takes the preview. This way, the service does not have to compute images.

`/api/photos/{number}/original` delivers all pixels of a photo, or a video, also in parts. The app only asks for it when somebody zooms in so far that the preview gets too coarse, or starts a video.

- If there is a large or converted version, this one is delivered. Otherwise, the service reads the original, and only reads it.
- The app only names the number of the photo, never a path. The service checks the area, follows no links and only delivers files whose size fits the index.
- If the storage is off, the service answers with 503. Timeline and large view keep working.

`/api/photos/{number}/info` gives all details of a photo with their source.

This includes all metadata of the file, also those that Picstead cannot use: EXIF, GPS, IPTC, XMP, comments and the details in videos. `nightly/metadata.py` reads them after publishing, at most one hour for each run. They are in `metadata.db`, because they need much space and the main database is copied in each run. The blocks of manufacturers (MakerNote) are not documented and therefore missing.

## Live Photos

Phones store a Live Photo as an image and a short video with the same name. `nightly/live.py` connects both if they are in the same folder, the video takes at most 5 seconds and the times taken do not contradict each other. The video then has no entry of its own: Timeline, albums and trash treat both as one item. `/api/photos/…/live` delivers it for playing. Without FFmpeg, the duration is unknown, and both stay separate.

## Videos

Picstead calls a separately installed FFmpeg. Without FFmpeg, only videos that the browser knows anyway can be played, and they have no still. If it is installed later, the next run reads the videos again.

- **Only real video files.** Otherwise, a playlist with the ending `.avi` could include files from foreign areas. Only certain formats and only this one file are therefore allowed.
- **The run converts old formats to MP4**, at most in Full HD. This happens after publishing, so that new photos do not wait. If there is not enough time, it continues in the next night.
- H.264, HEVC, VP9 and AV1 in MP4 or MOV stay as they are. Not every browser plays HEVC of newer phones.

## Places

For each GPS position, the run looks up the town in the data of GeoNames that is installed with it. It asks no service on the internet, so the position does not leave the device. If a photo lies within a city, the city applies and not the district, otherwise the closest town within 40 kilometers. The run estimates the size of a city from its population.

The data needs some hundred MB of memory for the lookup. The run only loads it if there are photos with a new position. German names are in `names_de.json`, which `backend/tools/build_german_names.py` creates.

### Estimated places

Where possible, photos without a position get the place of other photos of the same area, see `estimates.py`. First, the same camera within three hours counts, then the same event, if possible on the same day. At least four of five photos have to be in the same town, otherwise the place stays empty. Received photos carry the time of sending, so only the event counts for them. Folders covering more than 31 days do not count as an event.

An estimate is marked as “probably” in the app, does not appear on the map and is made anew by each run. The filter “Place estimated” shows all of them.

### Places by hand

`/api/places` gives a place to up to 500 photos, see `service/locations.py`. The log is `place_change`, the current state `photo_place`. A place by hand counts more than the position in the file and appears in the center of the town on the map.

All 235,000 towns of GeoNames can be chosen. The run writes them to `towns.db` once, so that the service does not have to load the data. If several towns of a country have the same name, the app names a large city nearby. The backup of entries by hand contains the towns that are used.

GeoNames only knows places from 500 inhabitants there, and some larger municipalities are also missing. Such places can be created, with a neighboring place or coordinates for the map. The same works for names of somebody's own such as “Home” or “School”. The town around them is kept in `town.near`, so the details show it and the search still finds the photos with it.

If wanted, an own place with coordinates also applies to all photos around it, see `service/nearby.py`. The run cannot read entries by hand, so the service assigns them: once after each run and after each change to places or areas. The result is in `near_place`.

- **Only in the same area:** The surroundings apply in the areas in which somebody has chosen the place for a photo. This way, the name from a private area does not appear at shared photos.
- **The closest own place wins**, and a place by hand at the single photo counts more. If somebody takes a new place back, the surroundings end as well. They stay if the photo that the place was made for is deleted or gets another place.
- **`own_place` names the areas** in which an own place counts. At first this is the area of the photo, so that nobody else reads the name. The page “My places” changes name, radius and areas or removes the place (`/api/places/own`). The log is `own_place_change`.
- Estimated places of photos without a position still follow GeoNames.

## Administration

The routes are in `service/admin.py`, the page in `web/src/admin-page.tsx`.

- **Right and password.** Only accounts with `admin` get in. Each change also needs the password, which is valid for 15 minutes. Nobody can take the right away from their own account, so there is always somebody left.
- **Accounts that only view** have `user.edits` switched off. The sign-in check of the service (`session` in `service/app.py`) then refuses every request that changes something, except for routes that only concern the account itself (`_OWN`). New routes are therefore closed to them by default. Administration is a right of its own and not affected. In the app, `MayChange` in `rights.ts` hides what would be refused.
- **Storage locations** are in `settings/areas.json`, see `picstead/areas.py`. Only the service writes the file. The run reads it and checks again whether each folder is in the configuration or below `photo_roots`. If it is damaged, both stop instead of going back to the old members.
- **Only members change an area.** Removed areas stay in the file. This way, a folder gets its old id back, and nobody takes the removed private folder of another person.
- **State and log** are written by the run to `progress.json` and `run-log.jsonl`, see `run_status.py`. Its lock shows whether it is still alive. Each message carries the areas whose paths it names. Whoever does not belong to them only sees that there was a message.
- **“Index now”** only changes the file `settings/run-request`. systemd starts the run through `picstead-run.path`, with the same limits as at night.

### Warnings

Administrators see above the timeline if no run has finished for two and a half days, if entries by hand cannot be copied or if the backup of the photos is too old. Another program makes the backup. Picstead only knows the time of a file of it (`service/backup.py`) and looks at it every ten minutes in a thread of its own, so that a hanging storage does not hold up the app.

### Notifications

Phones and computers can report the same, and photos “On this day”. This is Web Push: The browser registers with the service of its maker, and Picstead sends each message there.

- **The service stays without internet.** `service/notifications.py` looks every minute what is new, encrypts a message for each device (`service/web_push.py`, RFC 8291 and 8292) and leaves it in the folder `outbox`. `picstead send` (`outbox.py`) carries it on in a systemd unit of its own, which sees neither photos nor accounts.
- **Only known services.** The address comes from the browser of a user. `outbox.py` only accepts those of Google, Mozilla, Apple and Microsoft and follows no redirects, so that nobody can reach devices in the home network with it.
- **Only the subject.** A message contains a code such as `run-late` and the language. The words are in `web/src/push-text.ts`.
- **Everything once.** `push_sent` remembers what a device knows. A problem is reported again when it was solved in between. Memories come from nine in the morning.
- **A device belongs to a session.** Signing out ends its notifications, and so does the browser if it withdraws the address.

## Help from another computer

`picstead assist` makes a complete run of its own with an index of its own on a faster computer. Then it puts a file for each content into the handover folder, see `nightly/handover.py`: details, previews, features of faces and contents, metadata and converted videos.

- **The run on the device remains responsible.** It still reads each original itself and computes the fingerprint. It only looks for a result under exactly this fingerprint. If there is none, it computes it itself.
- **Results are foreign input.** The separate process opens images, and only JPEG in the expected size. Numbers, dates and features have to be plausible. Otherwise, the run discards the file and computes it itself.
- **Version and model have to be the same.** After an update on only one of the devices, the results are left unused.
- The handover folder is read-only for the run. The other computer removes its files after 30 days.

## Interface for AI programs

`/mcp` speaks the [Model Context Protocol](https://modelcontextprotocol.io/specification/2026-07-28) in the version of 28 July 2026 and in the older ones from March 2025. The protocol is in `service/mcp.py`, the four queries are in `service/mcp_tools.py`.

- **Off by default.** Without `[mcp]`, the service answers with 404.
- **Only from the home network.** It checks the address that the proxy on the same device has seen. The service refuses requests from web pages of foreign origin.
- **One key for each program,** see `service/ai_access.py`. Only its fingerprint is stored. It is valid for chosen areas and ends when somebody revokes it or changes the password. The session of the browser does not count here.
- **Only reading, only details.** Pictures, coordinates, file names and names of people are in no answer. Whoever knows a name can search for it.
- **Log:** The latest 500 queries of each key stay stored, the app shows 50.

## Search

`/api/search?q=` delivers the results in the same form as a year, at most the latest 10,000. `/api/tiles/{run}?ids=` adds packs with up to 100 tiles. In the app, `search.ts` presents the results like a small library. Timeline and large view are therefore the same as for all photos.

- Each word has to match the date, the place or the name of a folder. The start of a word is enough.
- Dates can be a year, period, month, day or season, for example “2024 to 2026”, “August 2027”, “24 December” or “winter”. The German forms such as “2024 bis 2026” and “24.12.” work as well.
- Places can be found in German, English and the language of the country, with and without umlauts.
- Photos without a GPS position can be found by the names of their folders.
- There are also filters for area, camera, type and missing details. “Without date” finds photos whose time is unknown. “Date in conflict” finds photos whose sources are more than a month apart, or more than a day for camera and file name, see `picstead/conflicts.py`. The date of the file does not count for this.

## Albums

Albums come from folders, see `picstead/albums.py`. `20270802_Urlaub_Hallstatt` becomes the album “Urlaub Hallstatt” of 2 August 2027.

- Folders within an event belong to the album. Otherwise, the closest folder with a name counts. Folders for years and months and those of cameras such as `DCIM` are no albums.
- The id is made from area and folder. If a folder is renamed, it is a new album.
- The app opens an album as a search with `album=`. The cover is a favorite, otherwise the first photo.
- **Own albums** are in `changes.db`: `album_change` is the log, `own_album` and `own_album_photo` follow from it. An own album belongs to the area of its photos. Everybody who sees the area can change it. Files stay where they are.
- **The selection stays when the page changes** (`collecting-hook.tsx`), so that photos from several views can be collected. Only an action, “Done” or a reload ends it. What only fits one page, such as “Remove from album”, is only offered if all photos were selected there.
- `/api/changes/many` changes up to 500 selected photos at once, either all or none. Because somebody has selected the photos, even the last copy may go to the trash here. For a stack in the timeline, the app sends all of its photos for album and trash.

### Sharing by link

Guests see an album without an account. This is the only part of Picstead that may be reachable from the internet, so it is separate from everything else.

- **Two programs.** `service/sharing.py` copies what guests may see into the folder `shared`. `picstead share` (`service/guests.py`) shows it. It has its own user, port and page (`web/src/guest.tsx`), and can read neither library nor accounts. An error in it reveals shared previews at most.
- **All addresses begin with `/s/`.** So the proxy can let exactly this through. The page is built on its own by `web/vite.share.config.ts` and contains nothing that talks to the app.
- **The link is the key:** 192 random bits. In the folder, files are named after its hash. Photos have names that do not tell which original they belong to. Requests are not logged, because their addresses are secret.
- **With a password,** the program gives out a key that has to be in the address of each photo. After five wrong attempts, it waits.
- **It follows the album.** Every minute, the service compares the folder with the album, as the person who created the link may see it at this moment. Trash, private areas, deleted albums and lost rights therefore also apply to guests. The program for guests checks the end of a link itself.
- **Turned photos** get a note in the copy about how to show them, so the service does not have to open images.

## Trips

`/api/trips` suggests albums for trips, also for those with several places, see `service/trips.py`.

- **Home** is, for each year, the region with photos from the most weeks, and further ones with at least eight weeks, such as that of the grandparents. Moving house therefore does no harm. Without at least four weeks with places, there are no suggestions.
- **A trip** starts with the first photo more than 60 km away and ends with the first one back home, or after two days without a place, four on distant trips. Days at sea therefore do not end it. It needs ten photos on at least two days.
- **Stops** are places with at least three photos. Places within 15 km count as one. If at least three are far apart and there are photos far from any town, the app suggests “Cruise” as a name. This is only a guess.
- **Outings** are single days away from home with at least 15 photos. They are not among the highlights.
- **Names** get the month and year in the app, such as “Hallstatt, August 2027”, and can be changed before saving.
- **Received photos** without camera and without place are left out, and so are photos from home.
- If there is an album with mostly the same photos already, no suggestion appears. A refusal applies to everybody in the area and is in `changes.db`.

## Changes by hand

Favorites, rotations and the trash are in `changes.db`, which only the service writes. Originals and index stay unchanged.

- **The log is the truth.** The table `change` only grows. The current state in `edit` can be created from it at any time. Undoing is simply another change.
- **The last change applies.** The order at the service counts, not the clock of the device.
- **Sending twice does no harm.** The app gives each change a random id and may send it again after a network error.
- **The assignment survives a loss of the main database.** Each entry also names fingerprint and path of the photo.
- **Favorites belong to the photo**, so they apply to all members of the area. The log records who made them.

The app shows a change at once and takes it back if it cannot be saved. The rotation is added to the one from EXIF, and only the browser applies it.

If `storage.log_copy` is set, the service copies the file there at most once a minute as soon as something has changed. It first writes a complete copy on its own device, because a database must not be used through a network share. `picstead restore` puts a copy back in place. If a new index has given other numbers to the photos, it finds them by area, path and fingerprint.

### Entries next to the photos

In areas under `[entries]` in the configuration, the run writes `.picstead.json` into each folder with entries.

1. **Collecting:** The run cannot read `changes.db`. The service therefore leaves all entries by number of the photo as `entries.json` in the folder for settings (`service/entries.py`), at most once a minute. It leaves out photos that are shown in another area than the one of their file.
2. **Writing:** After publishing, `nightly/entries.py` puts each entry into the folder where the photo is now. A file is only replaced if its content differs, and removed if nothing is left. Areas that could not be indexed completely are left out.
3. **Reading back:** `picstead read-entries` (`service/read_entries.py`) finds the photos by fingerprint, if possible in the same place, and enters what is missing with the same functions as the app. The database wins: a kind of entry that has any history for a photo stays as it is. The files count as foreign input, and a damaged one is left out as a whole.

**An empty database never replaces the files.** Each `changes.db` has a random origin, which is in each file. The run only replaces files whose origin is in the table `origin`. A new or restored database gets a new origin and only knows the old one after reading back. If more than half of the entries belong to unknown photos, the index is new, and nothing is written either.

### A photo in another area

`/api/areas` assigns photos to another area, for example a private one, see `service/area_changes.py`. This applies at once. The file stays where it is until somebody confirms to [move it as well](#sorting-into-folders).

- **The valid area** is in the views `dated` and `visible`. Each query that decides who sees a photo has to use them. `timeline` and `photo` only know the area in which the file lies.
- **Copies and other versions** of the same photo move along, otherwise it would stay visible for others.
- **Faces** leave their group. This way, a name that is given later in the private area has no effect on the shared one. Known names stay on both sides.
- **Albums** belong to an area. A photo is missing there as long as it is elsewhere.
- Each person can only switch between their own areas and only undo their own switches.
- **Limit:** The file can still be seen in the folder on the storage, and so can its name in messages of the run.

## Descriptions

- **From the file:** `nightly/captions.py` chooses title, description and keywords from the metadata. Texts that only name the camera, such as “SONY DSC”, do not count.
- **By hand:** `/api/captions` writes an own text, see `service/captions.py`. It replaces the one from the file on the page and also applies to copies in the same area. The search knows both.
- **File names:** The search finds “IMG_1234” or “IMG_1234.jpg”, also by the number alone unless it is a year.

## Tags

`/api/tags` gives a tag to up to 500 photos or takes it away, see `service/tags.py`. The answer only names the photos for which something has really changed. This way, “Undo” does not take away an older tag from anybody.

- A tag exists as long as a photo carries it. Upper and lower case do not matter.
- **The log** is `tag_change`, the current state is in `photo_tag`.
- The free search finds tags like places, so also by their first letters. The filter `tag=` demands exactly this one.
- Suggestions only name tags from areas that somebody may see.

## Who took the photo

The first known statement counts, see `service/photographers.py`:

1. a name by hand for this photo (`by_change`, current state `photo_by`)
2. the person to whom the camera is assigned at this time (`owner_change`, current state `camera_owner`)
3. the name in the file, which some cameras write

An assignment applies to an area and only where there are photos of this camera. This way, it reveals nothing about cameras in a private area. A camera is only its model. Two cameras of the same model can therefore only be told apart by the period or by hand.

## People

The search for people is off until `[faces]` in the configuration switches it on. The code for it is not loaded before, its libraries are an extra of their own (`--extra models`).

- **Run:** `nightly/faces.py` looks for faces in the large previews of new contents, at most `minutes` for each run. Then it groups them anew for each area, so that a private area never has an effect on a shared one.
- **Features** are only in `faces.db`. The service never opens the file, and it is not part of the published state. That one only contains rectangles and numbers of the groups. When the search is switched off, the next run deletes the file.
- **Names** are entries by hand. The log is `face_change`, the current state `face_label`, see `service/people.py`. An entry refers to a spot in a photo and not to features or groups, so it survives another model.
- A name applies to the whole group or only to one face. The entry for a single face comes first. “Nobody” is an empty name.
- In the full-screen view, a name appears while the mouse is over the face, see `web/src/face-names.tsx`. On phones, the names are in the details.
- `/api/people/faces` lists all faces of a person, see `web/src/faces-page.tsx`. Faces of one group stay next to each other, the largest group first. So a wrong group stands out, and single mistakes can be selected and corrected together.
- **Corrections teach the run.** The service leaves `faces.json` in the folder for settings, see `service/face_examples.py`. It has places in photos and numbers in place of names, and nothing about photos that were moved to another area. `nightly/corrections.py` then divides groups: if one got two names, its faces are divided among them. And a face that looks clearly more like a corrected one than like its own group follows the correction. Groups without a contradiction stay exactly as they are.
- A group that only exists because of corrections has the name of the corrected faces (`taught_face`). All of this is made anew by every run, so taking a correction back is enough to undo its effect.
- Like a tag, a person is only their name. Two groups with the same name are one person.

### Raw data

The expert mode shows why a face has its name. It is a choice under “Account” for each device, see `web/src/expert.ts`.

- The run calculates the numbers together with the groups (`face_raw`, `face_model`), because the service has no features: the certainty and size of a face, its average similarity to its group, and the three most similar other groups with at least three faces. Everything is made anew by every run.
- `/api/photos/{photo}/raw` adds names and sizes of the groups and where a name comes from, see `service/raw.py`. Groups of areas that the user cannot see are left out. After a photo was moved to another area, its faces have no group and no similarities until they are in one of the new area.
- `web/src/raw-data.tsx` shows a frame around each face in the large view and a table in the details. Other raw data gets a key of its own in the answer and a part of its own there.

### Another model

The model for comparing can be replaced. It has to be in the ONNX format, accept an aligned face as `1 × 3 × 112 × 112` and return a row of numbers. SFace, ArcFace and related models work like this.

| Setting in `[faces]` | Meaning |
| --- | --- |
| `recognizer` | Path of the file, readable for the run |
| `same` | From this similarity (0 to 1), faces count as the same. Each model needs its own value. |
| `mean`, `scale` | The model gets `(color value - mean) / scale`. |
| `bgr` | `true` if it expects blue before red |

After a change, the run discards all features and searches anew. The names stay.

## Contents

This search is also off until `[contents]` switches it on.

- **A model describes each photo** as a row of numbers, see `nightly/contents.py`. It only gets the tile. The numbers stay in `contents.db`.
- **The words are prepared.** `tools/build_words.py` has computed `data/words.npy` from `tools/words.txt` with the matching text model. The Pi therefore needs no text model. Each word has a German name, which is also its key, and an English one. New words take effect after the next run, without describing the photos again.
- **A photo gets at most six words.** What counts is how similar a word is to the photo and how unusual this is for the word. Tried with 4,000 photos from COCO, 84% of the words were right, and 66% of the larger things were found. It is worse at rare things.
- **The search** compares whole words with at most two more letters. “Hund” therefore also finds “Hunde”, but “Bahn” does not find “Bahnhof”.

Model and words belong together. Whoever changes the model has to compute the words again.

### Models in the run

The steps with a model run at the end and in a process of their own, see `nightly/apart.py`. New photos can be seen by then, and a crash of the libraries does not stop the run. The results appear as a second state.

## Meter readings

This is also off until `[meters]` switches it on. It needs `[contents]`, because only photos with the word “Zähler” (meter) are read.

- **Two small models read text**, see `nightly/textmodel.py`. They are good at print, but often not at the reading itself: Displays reflect, and wheels stand between two digits.
- **The unit shows where the reading is.** `nightly/meterreading.py` looks for “kWh” or “m³” and reads the spot to the left of it 30 times, each time cut out a little differently. The most frequent answer applies. If less than 60% agree, the reading counts as uncertain.
- **Bidirectional meters** alternate between consumption (1.8.0) and feed-in (2.8.0). Without a readable code, the app asks.
- **Water meters** with wheels behind curved glass are not read reliably. Their reading is entered by hand. Once the kind is known for a meter number, it applies to all photos of this meter.
- **Off for single accounts:** The column `meters` of `user` in `service.db` switches the whole function off for one person, under “Account” or in the administration. `/api/meters` then answers with 404, and the details of a photo say nothing about a reading. Readings and entries stay, also the choice to hide photos of meters in the timeline.
- **Histories** are arranged by `service/meters.py` by kind, meter number and register. A meter never runs backwards: Readings that do not fit into the longest rising row are marked and do not count for the consumption.
- **Home automation** gets the newest reading of each meter through MQTT. The service has no access to other devices, so `service/meter_export.py` only writes `waiting.json`, and `picstead publish` (`publish.py`) hands it to the broker in a unit of its own. Afterwards, `sent.json` says what the broker knows. Values that are gone, for example after correcting a meter number, are removed there.
- **Hiding** is up to each account. It only affects photos with a known reading. They stay in search and albums.

## Dates by hand

`/api/dates` sets the date taken for up to 500 photos, see `service/taken.py`. This can be an entered date, the statement of a certain source, such as the folder name, or the return to the automatic choice.

- **The year is enough.** `2005-00` stands for a year without a month and is sorted after January of this year.
- **The log** is `taken_change`, the current state is in `taken`. Undoing names the id of the earlier change, and each photo gets back what applied before.
- **The views `dated` and `visible` insert the date.** It therefore applies at once in timeline, search, albums and memories. The nightly run still makes stacks and Live Photos from the statements of the files.
- Photos with the same date and no time are in the order of their file names.
- **Shifting** changes all chosen photos by the same time, for example if the clock of the camera was wrong. Photos without a time stay as they are.

### Conflicting dates

If camera, file name or folder name very different days, the photo waits for a decision under “Tasks”, see `service/date_rules.py`. `conflicts.py` says when two statements contradict each other.

- **Groups** have the same folder, the same camera and the same sources. A decision applies to all photos of the group. Larger groups come first.
- **A rule** is for example “Folder name before camera”. It applies to one area, but only to photos whose sources contradict each other, also to future ones. A date by hand comes before any rule. If several rules fit, the more exact source wins.
- **The modification date of the file** cannot be chosen, because it changes with each copy. It can still be used by hand.
- **The log** is `date_rule_change`, the valid rules are in `date_rule`. After each run and each change, the service computes once what they mean for each photo and keeps it in `ruled_date`.

## Duplicates and trash

`/api/cleanup` names photos that are in the same area several times with exactly the same content. The suggestion is to keep a favorite, otherwise the copy in an event folder, then the one in a folder for a year or month.

- **The trash is only a mark.** The service hides marked photos everywhere. The file stays in its place until somebody confirms deleting it for good.
- **The last copy stays visible.** The service refuses to put it into the trash. Another version of the same photo counts as a copy. When sorting out, for selected photos and in the large view, it is possible nevertheless, because somebody chooses the photo themselves there. The large view then goes on with the next photo and only removes the shown one, also from a stack.
- **Not everybody has to be allowed to delete.** Administrators can take the right from an account (`user.deletes` in `service.db`). The service then refuses to put photos into the trash, to empty it, and to move photos to an area that fewer people see. Restoring stays possible through the API. The app hides the trash, duplicates and suggestions for sorting out.
- **Queries for photos use the view `visible`**, not the table `timeline`. Only this keeps the trash hidden.
- The state that the app compares consists of the number of the run and the last change to trash, stacks or dates. If it changes, the app loads again.

### Deleting for good

The service cannot delete. It writes the confirmed request to `settings/trash.json` (`service/trash_requests.py`), and the next run carries it out before it reads the folders (`nightly/emptying.py`). The run does not trust the request, but checks everything itself:

1. **Permission:** Only areas under `[trash]` in the configuration. The app cannot change this.
2. **Period:** 30 days since the photo was last put into the trash.
3. **The same file:** Number, location, size, time and the complete content have to match. Numbers are random, so no old request fits any more after the index was lost.
4. **Still wanted:** Right before each photo, the run checks whether it is still in the request. Restoring takes it out of the request first and then out of the trash. If the first fails, both fail visibly.
5. **Log:** Each file is in `trash_file` before it disappears. After an interruption, the next run sees what has been deleted already.

For a Live Photo, both files are checked first, then the video disappears and the image last. Photos that belong to another area in the app than their file stay. The number of a deleted photo stays known. It is therefore in the trash again if the file comes back, and is not deleted once more by itself.

## Other versions

`nightly/versions.py` finds the same photo in different files, for example made smaller by a messenger or converted from HEIC. Only photos within an area are compared.

- **Candidates** have almost the same 64 bits as for the stacks and the same aspect ratio. If both name a time from EXIF, it has to be the same.
- **Then the image itself decides:** The tiles may not differ clearly at any spot. A burst therefore drops out, because camera or people move a little. The limit was tried with 117 free photos. Photos of almost a single color cannot be judged this way.
- **Results stay stored** (`comparison`), so that the run only compares new photos, at most 10 minutes each night.
- **Comparing** shows two versions side by side (`compare.tsx`). Zooming and moving apply to both. This also works with two selected photos.
- The app suggests keeping the version with the most pixels. `distinct` records that somebody wants to keep the others as well.

## Import from a cloud

`[import]` in the configuration says into which areas the run may copy. The service only sees numbers.

1. **Checking** (`nightly/import_check.py`): After indexing, the run looks at each new file of the export once and remembers checksum and features in `import.db`. This gives the result in `import_file`, computed anew as soon as export or library change. Only when all files are read is it clear which version is the best.
2. **Compared** are the area itself and areas that all of its members see anyway. Otherwise, the result would reveal something about private photos of others. The run recognizes deleted photos by the checksum, and smaller versions of them by time taken and features (`deleted_look`). No preview is kept for this.
3. **Request** (`service/import_requests.py`): The confirmation applies to exactly one result, recorded in a checksum. Only the service knows what is in the trash and adds it.
4. **Copying** (`nightly/importing.py`): The file is created under a hidden name and only gets its own when the checksum is right. Nothing is overwritten, a name that is taken gets a number. Each step is in the database before. After indexing, the run compares the checksum once more. At most half of the time goes into copying, so that the photos appear in the same night.
5. **Statements of Google** (`nightly/takeout.py`, `nightly/told.py`) belong to the content of a file (`told`) and count as a source of their own, `export`. For the date, it comes after camera, file name and video file and before the folder.

A video belongs to a Live Photo if it lies next to an image with the same name and takes at most five seconds. If the image is there already, the video stays in the export as well.

## Comparing with a foreign folder

`picstead compare`, see `nightly/import_preview.py`, says before an import which photos are new, duplicate or better than in the library. It uses the same rules as the search for other versions, only reads and stores nothing.

`picstead check-backup`, see `nightly/restore_test.py`, compares files of a trial restore with the checksums in the index. Files with the same content and the same name show which part of the library belongs to the folder. The result is in `restore-test.json` without file names and appears in the administration.

## Sorting into folders

`/api/sorting`, see `service/sorting.py`, shows into which folder each photo would move.

- **Events:** An own album over at most 60 days becomes `2027/20270802_Urlaub_Hallstatt`. If a photo belongs to several, the shortest counts. The page also offers the trips and outings that have no album yet. Month and year at the end of the name are left out, because the folder starts with the date.
- **Whole folders:** A folder with a name whose photos lie within 60 days moves as a whole to its year, so `Hallstatt` becomes `2027/Hallstatt`. Up to 5 % of its photos at each end of the period may have other dates. Folders that are already below a year stay, and so do those with event folders inside. This goes together with the option for existing event folders.
- **Everything else** would move by date taken into a folder for the month such as `2027/2027-08`.
- **These stay:** photos in event folders, in other folders with a name, and photos without a date. Folders such as “Eingang” or “MobileBackup” do not count as a name. Single folders with a name can be released, then the same applies to their photos as to all others. Subfolders with a name of their own are offered separately. If wanted, the preview also shows how existing event folders would move to their year.
- **If the file name exists already,** the file would get a number. Image and video of a Live Photo stay together.

Only `nightly/moving.py` can sort files, and only in areas under `[sorting]` in the configuration. The app cannot change this list.

1. **Request:** Somebody confirms the preview. A checksum makes sure that it is exactly the one shown. The service writes the request to the log (`sort_change`, `sort_move`) and leaves it for the run as `sorting.json` in the folder for settings.
2. **Plan:** The run takes each file into its database one by one before anything moves. It does not trust the request: Paths have to stay within the area, and size, time and checksum have to fit the index.
3. **Moving:** Within an area, files are only renamed, never copied, overwritten or deleted. What belongs together moves together or not at all.
4. **Checking off:** Then the run changes the paths in the index. The numbers of the photos stay, and nothing has to be read again. If the last run was interrupted in between, the next one sees from the files how far it got.

If the right to write or the folder is missing, the request waits. Undoing is a new request in the opposite direction and also removes the empty folders that were created for it. The trash stays a mark.

**Between areas** the same happens for photos whose area in the app is not the one of their file. Both areas have to be under `[sorting]`, and only members of both can confirm it. A request has one source and one destination (`new_area`).

- If renaming is not possible because of another drive, the run copies under a hidden name, writes everything to the drive, compares the checksum of the copy, and gives it its name. The originals of a group only go when all of its copies are complete. `sort_move.copying` is set before, so that the next run knows what an interrupted one was doing. As soon as the first original is gone, the group can only go forward.
- Undoing moves the files only. The service makes sure in `photo_area` that the photos stay where they are in the app, because otherwise others would see a private photo.

## Sorting out

`/api/review/screenshots` and `/api/review/blurry` name photos that somebody can look through one by one. Decisions are always made by hand. Favorites and photos with the decision “Keep” do not appear there any more.

- **Screenshots** are recognized by the file name. PNG files without a camera in the format of a phone screen are added.
- **Blur** is measured by the nightly run in the previews, at most 20 minutes each night. It compares fine with coarse details in the sharpest spots, so that a blurred background does no harm. The limit is chosen carefully: Shaky photos often slip through, but hardly any sharp ones appear.

## Stacks

The run groups photos of the same moment, for example a burst. The timeline only shows the cover photo. Search and “Clean up” still show each photo.

- **Time and looks count:** The photos are from the same camera, at most 20 seconds apart and look similar. For this, `nightly/stacks.py` compares 64 bits for each photo, computed from the tile, and the average color. The limits were only tried with artificial photos.
- **A stack stays in its area** and is only a view. Files do not change.
- **Corrections belong to photos, not to stacks.** `cover` chooses the cover photo, `split` starts a new stack at a photo. Dissolving means splitting at each photo. This way, corrections stay valid if a later run finds other photos.
- **Edited versions** are in a stack with their original if the name reveals it: `IMG_E1234.JPG` belongs to `IMG_1234.HEIC`, `Zoo-bearbeitet.jpg` or `Zoo-edited.jpg` to `Zoo.jpg`. Both have to be in the same folder and, if known, have the same time taken.
- Without a choice, the edited version is on top, otherwise the oldest photo.

## Map

The map needs no map service. Nobody outside learns where photos were taken or which region somebody looks at. In return, it only shows borders, larger lakes and towns, no streets.

- `/api/positions` names the locations, combined to about one kilometer. The search accepts a section of the map with `box=`.
- `map.ts` calculates, `map-drawing.ts` draws on a canvas. The photos above it are normal buttons. If they are too close, the app combines them.
- `backend/tools/build_map.py` creates `web/src/data/map.json` from Natural Earth.

## On this day

`/api/memories?today=` names a photo of the same calendar day for each earlier year, favorites first. The app sends the date, because its time zone counts. Photos without a date are left out.

## Collages and memories

`/api/highlights?today=` adds up to four more suggestions, see `service/highlights.py`.

- **Trips** appear in later years at the same time, with a margin of four days.
- **Collages** exist for people, chosen contents, the same month and the favorites of earlier years. A theme needs twelve photos. Screenshots, blurry photos and duplicate files are left out.
- **Chance** only depends on day and theme. The suggestions therefore stay the same for a day, without the service storing them.
- **The app draws** the collage itself on a canvas. Only sharing or downloading creates a file, and that one is on the device.
- “Do not suggest any more” applies to an account and can be taken back under “Account”.

### Review of the year

The page `#yearbook` suggests photos of a year for a book and makes a PDF of it.

- **Chapters:** `service/yearbook.py` makes one for each longer trip and one for each other month. Larger ones, those with favorites and trips get more photos. Within a chapter, one photo comes from each part of the time, favorites first. The same photos are left out as for collages, and so are those below another one in a stack.
- **Changes stay on the device.** The service sends about five times as many photos as suggested. What somebody takes out or adds, and the title, are in the storage of the browser.
- **The app writes the PDF,** so no library and no font is needed. `pdf.ts` puts the previews into the file as they are, and texts as pictures. `yearbook.ts` arranges up to four photos on a page without cutting anything off.
- **Resolution:** Previews have at most 2016 pixels. That is about 170 dots per inch for a single photo on a page in A4, and more than 250 if two stand next to each other.

## What is still missing

Planned features and known gaps are in [roadmap.md](roadmap.md).
