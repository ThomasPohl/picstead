<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="Picstead" width="320">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/ThomasPohl/picstead/actions/workflows/ci.yml"><img src="https://github.com/ThomasPohl/picstead/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-3d4bb8" alt="License: Apache 2.0"></a>
  <a href="backend/pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-3d4bb8" alt="Python 3.11 or newer"></a>
  <a href="docs/raspberry-pi.md"><img src="https://img.shields.io/badge/runs%20on-Raspberry%20Pi%20%7C%20Linux%20%7C%20Windows-3d4bb8" alt="Runs on Raspberry Pi, Linux and Windows"></a>
</p>

Picstead shows your own photo collection in the browser and on the phone without giving it away. The originals stay on your own storage. A nightly run indexes them, a small service delivers the web app. Both are meant for frugal devices such as a Raspberry Pi and also run on Windows. The app speaks English and German.

**State:** Early prototype. These things work:

- timeline, large view, slideshow, videos, Live Photos, a map of the world and the latest state without a connection
- search by date, place, folder name, people and contents, with filters
- favorites, tags, own descriptions, rotating, sharing and downloading
- albums from folder names and by hand, suggested albums for detected trips, memories of earlier years and collages that change every day
- setting date and place, own names for places such as “Home”, clarifying conflicting dates, assigning cameras to people, assigning single photos to a private area
- stacks of similar photos, hiding exact duplicates and smaller versions, suggestions for sorting out screenshots and blurry photos
- reading electricity and gas meters, also for home automation through MQTT
- a review of the year with the best photos, as a PDF for printing
- links to single albums for people without an account
- notifications on the phone if the nightly run or the backup has problems, and for memories
- managing users, storage locations and runs in the app

Picstead only reads the originals. It only moves files into folders by year and event if this is [allowed in the configuration](docs/raspberry-pi.md#sorting-photos-into-folders) and confirmed in the app. In the same way, a photo can only be deleted for good with a [permission of its own](docs/raspberry-pi.md#emptying-the-trash) and after at least 30 days in the trash. If you want, Picstead writes what was entered by hand [next to the photos](docs/raspberry-pi.md#entries-next-to-the-photos), copies missing photos from an [export](docs/raspberry-pi.md#importing-photos-from-google-photos-and-icloud) of Google Photos or iCloud, and gives AI programs in the home network read access through [MCP](docs/raspberry-pi.md#connecting-ai-programs-mcp).

## Trying it out

You need [uv](https://docs.astral.sh/uv/) and Node.js from version 22. The folder for tests only contains artificial photos. For videos, also install [FFmpeg](https://ffmpeg.org/), it is not part of Picstead.

```sh
cd web
npm ci
npm run build

cd ../backend
uv run picstead testdata ../data/test
uv run picstead --config ../data/test/config.toml run
uv run picstead --config ../data/test/config.toml user add anna
uv run picstead --config ../data/test/config.toml serve
```

Then the app runs at <http://127.0.0.1:8420>. `anna` sees both areas of the folder for tests, `ben` only the shared one.

The search for people also needs `uv sync --extra models`, `enabled = true` in the section `[faces]` of the configuration and `picstead models` once. The same applies to the search for contents with the section `[contents]`, and to reading meters with `[meters]` in addition.

To measure speed, more and larger photos can be created, for example with `--count 1000 --size 4032`.

## Setting it up

For a Raspberry Pi and other Linux devices, there is a [step-by-step guide](docs/raspberry-pi.md) with an installation script and service files. By hand, it works like this:

Copy [config.example.toml](config.example.toml), adapt it and store it outside of the repository. Domain, paths, accounts and credentials never belong in the repository.

The service can only be reached on its own device. For other devices in the home network, it needs a proxy with HTTPS in front of it, for example [Caddy](https://caddyserver.com/).

| Command | Purpose |
| --- | --- |
| `picstead run` | Index all areas once. With `--max-minutes 120`, the run stops in time and continues the next time. |
| `picstead serve` | Start the service |
| `picstead share` | Show shared albums to guests, see the [guide](docs/raspberry-pi.md#sharing-albums-by-link) |
| `picstead publish` | Pass [meter readings](docs/raspberry-pi.md#passing-readings-on-to-home-automation) on through MQTT |
| `picstead send` | Send waiting [notifications](docs/raspberry-pi.md#notifications-on-the-phone) |
| `picstead assist` | Do the expensive steps in advance on a faster computer, see the [guide](docs/raspberry-pi.md#moving-expensive-steps-elsewhere) |
| `picstead models` | Download the models for the search for people and contents and for meters, see the [guide](docs/raspberry-pi.md#finding-people-and-contents) |
| `picstead user add NAME` | Create an account, likewise `list`, `password`, `remove` and `admin`, which allows managing Picstead in the app |
| `picstead read-entries` | Read back entries that lie [next to the photos](docs/raspberry-pi.md#entries-next-to-the-photos) |
| `picstead check-backup FOLDER` | Check whether files restored from the backup match the library, see the [guide](docs/raspberry-pi.md#trying-to-restore) |
| `picstead compare FOLDER` | Show what an import of this folder would add, without changing anything, see the [guide](docs/raspberry-pi.md#checking-in-advance-what-an-import-would-add) |
| `picstead testdata FOLDER` | Create artificial photos for tests |

After an update, the app only shows photos again when `picstead run` has run once.

## Developing

```sh
cd backend
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -n auto

cd ../web
npm run build && npm test
```

For work on the web app, `npm run dev` starts a development server that passes requests on to the running service.

Code, comments, addresses, commit messages, documentation, issues and pull requests are in English. The app speaks English and German, so each new text needs [both languages](docs/architecture.md#languages). Real photos, private folder names and addresses belong neither in tests nor in commits. [docs/architecture.md](docs/architecture.md) explains how the parts work together. [docs/roadmap.md](docs/roadmap.md) lists what is planned.

## License

[Apache License 2.0](LICENSE). The licenses of the libraries used are in [docs/licenses.md](docs/licenses.md).
