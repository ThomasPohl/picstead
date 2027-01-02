# Roadmap

These features are planned, but not built yet. The order is a proposal and can change. Each one comes as its own pull request and is removed from this list with it. The [rules that the code relies on](architecture.md#rules-that-the-code-relies-on) apply to all of them.

## 1. Further rights for each user

Today, administrators decide who may manage Picstead and who may delete photos. A right such as “only view” is to follow, for example for children or guests.

- The service checks each right, the app only hides what is not allowed.
- Existing accounts keep what they may do today.
- To be decided: whether sorting, importing, and changing dates, places and people get rights of their own, or whether “only view” covers them all.

## 2. Names, places and albums next to the photos

Entries by hand are in `changes.db` and can be [copied to another place](raspberry-pi.md#copying-entries-by-hand). In addition, a small readable file in each photo folder is to hold what was entered for its photos: people, places, albums, favorites, dates and descriptions. This way, the entries survive even if the database is lost.

- Only the nightly run writes these files, and only in areas where the configuration allows it.
- If a photo moves, its entry moves with it.
- The photos themselves stay unchanged.
- To be decided: how the entries are read back, and which side wins if both differ.

## 3. Moving files between areas

If a photo is moved to another area in the app, it is only shown there. The file stays in its folder. The run is to move the file as well.

- It works like sorting into folders: allowed in the configuration, confirmed in the app, and it can be undone.
- Photos that belong together, such as both parts of a Live Photo, only move together.
- Areas can be on different drives. The file is then copied, checked and only removed afterwards.

## 4. Slideshow

Albums, trips and search results are to play by themselves in full screen, also on a tablet or television with a browser. Videos play to their end, and the screen stays on.

## 5. Notifications on the phone

Administrators are to hear about it if the run fails or a backup is too old. Whoever wants to also gets a hint at “On this day”.

- Each user switches notifications on for each device, and chooses the kinds.
- Notifications pass through the service of the maker of the browser. They therefore contain no names, places or photos.
- On the iPhone, this only works if Picstead was added to the Home Screen.

## 6. Sharing an album through a link

Somebody without an account is to see one album, and nothing else.

- A link expires, can be withdrawn at any time, and can have a password.
- Shared photos contain no place and no other metadata, unless this is chosen.
- It is switched off until the configuration allows it. It only helps outside the home network if Picstead can be reached from there, which everybody has to decide for their own installation.
- To be decided: who may share, and whether photos can be downloaded.

## 7. Review of the year as a PDF

Picstead is to suggest the best photos of a year from favorites and trips. The suggestion can be changed and saved as a PDF, for example for a photo book.

- To be decided: size of the pages, and whether the app or the nightly run creates the file. The license of a library for this must fit, see [licenses.md](licenses.md).

## 8. Meter readings for home automation

Meter readings are to be passed on to a home automation system. To be decided: whether Picstead sends them, for example through MQTT, or the other system fetches them.

## Smaller gaps

- Take over descriptions when importing, and albums for photos that are there already.
