# Picstead on a Raspberry Pi

This guide sets up the service and the nightly run on a Raspberry Pi 4 or newer. It also fits other Linux devices with systemd. Picstead only reads the photos. It does not move files until this is [explicitly allowed](#sorting-photos-into-folders).

> Installation and services are tested on Ubuntu 24.04 with artificial photos, but not yet on a Raspberry Pi and with a real network share.

## Requirements

- Raspberry Pi OS with **64 bits**, from version “Bookworm”. `getconf LONG_BIT` has to print 64.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and git
- Node.js from version 22, only for building the web app. It also works [without it](#without-nodejs-on-the-pi) on the Pi.
- FFmpeg for videos: `sudo apt install ffmpeg`. Without FFmpeg, the timeline only shows videos as gray tiles, and old formats such as AVI cannot be played. It can be installed later at any time.
- An SSD for `/var/lib/picstead`. The database and the previews are created there, an estimated 0.4 MB for each photo, and a few MB more with HEIC for the large version. Converted old videos are added. For a trial with few photos, the SD card is enough.

It is best to mount the SSD at `/var/lib/picstead` before the installation, for example in `/etc/fstab`.

## 1. Install

As a normal user, not with `sudo`:

```sh
git clone ADDRESS_OF_THIS_REPOSITORY picstead
cd picstead
deploy/install.sh
```

The script builds Picstead without special rights. Then it asks for the password with `sudo` and creates the following:

| Location | Content |
| --- | --- |
| `/opt/picstead` | Program and web app |
| `/etc/picstead/config.toml` | Configuration, at first a copy of the example |
| `/var/lib/picstead` | Accounts, log of changes, index and previews |
| `/etc/systemd/system/picstead*` | Service, nightly run and schedule |
| `/usr/local/bin/picstead` | Short command for accounts and runs |

It does not start anything yet.

### Without Node.js on the Pi

Build the web app on another computer, copy the folder `web/dist` to the Pi and call `deploy/install.sh --keep-web` there. Both devices need the same state of the repository.

## 2. Connect the photos

Picstead expects the photos in `/mnt/photos`.

### Network share

Create an account on the storage that may **only read** the photos. On the Pi:

```sh
sudo apt install cifs-utils
sudo install -m 0600 /dev/null /etc/picstead/smb-credentials
sudoedit /etc/picstead/smb-credentials
```

The file gets two lines:

```text
username=ACCOUNT
password=PASSWORD
```

Then copy the template and enter your own share in the line `What=`:

```sh
sudo cp deploy/mnt-photos.mount /etc/systemd/system/
sudoedit /etc/systemd/system/mnt-photos.mount
sudo systemctl daemon-reload
```

Service and run connect the share themselves when they start. This checks it before:

```sh
sudo systemctl start mnt-photos.mount && sudo ls /mnt/photos
```

### Disk at the Pi

Mount the disk at `/mnt/photos` in `/etc/fstab`. The group `picstead` has to be allowed to read the photos, because service and run belong to it.

## 3. Configure

```sh
sudoedit /etc/picstead/config.toml
```

Enter folder and members for each area under `[[areas]]`. The other values already fit this installation. Then create the accounts, with the same names as under `members`:

```sh
picstead user add anna
```

The first account may manage Picstead in the app. Other people get this right there or with `picstead user admin NAME`.

## 4. Start small

For the first trial, enter a single folder with some hundred photos as `path`.

```sh
picstead run
journalctl -u picstead-run
```

For each area, the log gives the duration and, under `read`, the number of photos read. From this, you can estimate how long the whole collection takes. A run stops after four hours and continues there in the next night.

If you change `path` to the folder above later, all paths change. Picstead recognizes the photos by their content. If too many are missing at once, the run stops and demands `picstead run --accept-missing`.

## 5. Start

```sh
sudo systemctl enable --now picstead.service picstead-run.timer picstead-run.path
curl http://127.0.0.1:8420/api/health
```

The run starts every night at 1:30. `sudo systemctl edit picstead-run.timer` sets another time:

```ini
[Timer]
OnCalendar=
OnCalendar=*-*-* 03:00:00
```

## 6. HTTPS with Caddy

The service only answers on the Pi itself. For phone and PC, it needs a proxy with HTTPS, otherwise signing in does not work. [deploy/Caddyfile.example](../deploy/Caddyfile.example) is a template for Caddy. It only admits home network and VPN.

If you do not want to open ports, get the certificate by DNS. Caddy needs an [extension for your DNS provider](https://caddyserver.com/docs/automatic-https#dns-challenge) for this. The name of the app is in a public register together with the certificate, so it should not reveal anything private.

## Managing in the app

Under “Account”, “Administration”, users and storage locations can be created, changed and removed. The state of indexing and the log of the runs are also there, and “Index now” starts a run at once. Before changes, the app asks for the password again.

- **Storage locations** lie below the folders in `photo_roots`. If you remove one, only its photos disappear from the app. The files stay, and if you add the folder again, favorites and albums are back as well.
- **Who may change photos:** Without “May change photos”, a user can only view, search, share and download. Favorites, albums, names, places, sorting and importing are then closed to this person, also in their private area.
- **Who may delete:** “May delete photos” can be switched off for each user. This person then cannot put photos into the trash, empty it, or hide photos from others by moving them to a private area.
- **Another network share** has to be connected by the system first, because Picstead may not do that. For this, create a `.mount` file as in step 2, for example for `/mnt/photos2`, and add this folder to `photo_roots`. With `sudo systemctl edit picstead picstead-run`, enter `Wants=mnt-photos2.mount` and `After=mnt-photos2.mount` under `[Unit]` for both.
- **Private areas stay private.** Administrators cannot add themselves to a storage location of other people. The log does not show file names from there either. However, whoever has administrator rights on the device itself or sets a new password for another person gets at their photos.

From the first change in the app, the `[[areas]]` of the configuration file do not apply any more. To return to them, delete `/var/lib/picstead/settings/areas.json`.

## Limiting memory

The service files limit the memory, so that other programs on the Pi keep running. Raspberry Pi OS usually switches off this function of the kernel. This command shows it, `memory` has to be in the output:

```sh
cat /sys/fs/cgroup/cgroup.controllers
```

If it is missing, add ` cgroup_enable=memory cgroup_memory=1` at the end of the only line in `/boot/firmware/cmdline.txt` and restart. Picstead also runs without this change, but then without a limit.

## Updating

```sh
git pull
deploy/install.sh
picstead run
```

Configuration, accounts and index are kept. If you installed before there was an administration in the app, add the lines `settings`, `photo_roots` and `on_request` from [config.example.toml](../config.example.toml) and run this once:

```sh
picstead user admin anna
sudo systemctl enable --now picstead-run.path
```

The script does not change your own copy of `mnt-photos.mount`. If it still contains `file_mode=0400` and `StopWhenUnneeded`, use the new template, otherwise videos and originals cannot be opened. After some updates, the app only shows photos again when a run has finished.

### Installations with German folder names

The templates used to have German names: `/mnt/fotos` is now `/mnt/photos`, `/mnt/handangaben` is `/mnt/entries` and `/mnt/uebergabe` is `/mnt/handover`. **An existing installation does not need to change anything.** The service files know both names, and the update touches neither configuration nor `.mount` files. In this guide, simply use your own names, also in the names of the files: `mnt-fotos.mount` instead of `mnt-photos.mount`.

## Copying entries by hand

Favorites, own albums, rotations and the trash are only on the Pi. After each change, the service can copy them to the storage, one file for each day with changes. The latest 30 are kept.

For this, share a **folder of its own outside of the photos** on the storage, and best create an account that may only write there. The credentials go into a file as for the photos, here `/etc/picstead/smb-credentials-entries`. Then:

```sh
sudo cp deploy/mnt-entries.mount /etc/systemd/system/
sudoedit /etc/systemd/system/mnt-entries.mount
sudoedit /etc/picstead/config.toml   # log_copy = "/mnt/entries" in the section [storage]
sudo systemctl daemon-reload
sudo systemctl restart picstead
```

The app shows under “Account” when the copy was last up to date. It contains no accounts and passwords, but names and folders of the photos.

To restore it, stop the service and name the file you want:

```sh
sudo systemctl stop picstead
sudo ls /mnt/entries
picstead restore /mnt/entries/changes-2027-08-14.db
sudo systemctl start picstead
```

This also works after a new installation, as soon as a run has indexed all photos: Picstead finds the photos by path and content. The previous state stays in the folder of the service as `changes-replaced-….db`. After a new installation, the accounts have to be created again.

## Entries next to the photos

Picstead can also write what was entered by hand into the folders of the photos, as a small file named `.picstead.json` in each folder: people, places, dates, descriptions, tags, albums, favorites, photographers and meter readings. These files are part of every backup of the photos, and a text editor can open them. Picstead itself can read them back, even if nothing else is left.

1. The run needs the right to write as for [sorting](#sorting-photos-into-folders), steps 1 and 2. If you have set this up already, skip this.
2. Allow it for the area in `/etc/picstead/config.toml`, then restart the service with `sudo systemctl restart picstead`:

   ```toml
   [entries]
   areas = ["test"]
   ```

The files are written at the end of each complete run. The photos themselves never change.

- **Whoever can open the folder can read the entries**, also without an account. Entries of a photo that was moved to another area in the app are therefore left out.
- **After a change** it takes until the next run. If a photo moves to another folder, its entry follows.
- **Not included** are owners of cameras, rules for dates, refused suggestions and accounts. The [copy of the entries](#copying-entries-by-hand) and the [backup](#backup) contain more, so keep them.
- **Switching it off again:** Remove the section `[entries]` and restart the service. The files stay and can be deleted.

To read the entries back, for example after a new installation, wait for a complete run first:

```sh
sudo systemctl stop picstead
picstead read-entries
sudo systemctl start picstead
```

This only fills gaps. If a photo already has a description in Picstead, the one from the file is ignored, and the same applies to all other kinds of entries. Until you execute this, a new installation leaves the files as they are, so that it cannot replace them with less. Do the same after `picstead restore`.

## Finding people and contents

Both are off until you switch them on yourself. Photos and results do not leave the Pi.

- **People:** The run looks for faces in the previews and groups similar ones. You give names in the app under “Collections”, “People”. To find mistakes, open a person and then “Check faces”. The next run learns from corrections, if `settings` is set under `[storage]`.
- **Contents:** The run recognizes about 350 things such as “beach”, “dog” or “Christmas tree”. The search finds them like places, in English and German.

```sh
sudoedit /etc/picstead/config.toml   # enabled = true in [faces], [contents] or both
picstead models                      # downloads the models once, 40 MB for people, 350 MB for contents
sudo systemctl restart picstead
picstead run
```

If the sections are missing, copy them from `config.example.toml`. Each search takes at most an hour for each run, large collections need several nights. With `enabled = false`, the next run deletes all features. The names you gave stay and apply again if you switch the search back on.

## Reading meters

The run recognizes photos of electricity and gas meters and reads the value and the meter number. In the app, they are under “Collections”, “Meters”, with history and consumption per day. Wrong values can be changed there, unreadable ones can be entered.

```sh
sudoedit /etc/picstead/config.toml   # enabled = true in [contents] and [meters]
picstead models                      # downloads another 27 MB once
sudo systemctl restart picstead
picstead run
```

Whoever does not need this can switch it off under “Account”. An administrator can do the same for other users. Everybody else keeps seeing the readings.

It works best straight from the front, without reflections on the display and so close that the meter fills the photo. For meters with several displays, each needs a photo of its own.

### Passing readings on to home automation

Picstead can send the newest reading of each meter to an MQTT broker in the home network. Most home automation systems contain one or an adapter for it. The adapter may have to run as a server (broker) for this.

1. If the broker needs a password, put it into a file that only the service can read. The command waits for the password, then press Enter and Ctrl+D:

   ```sh
   sudo install -m 0400 -o picstead-service /dev/stdin /etc/picstead/mqtt-password
   ```

2. In the configuration:

   ```toml
   [mqtt]
   enabled = true
   host = "192.168.1.10"
   user = "picstead"
   password_file = "/etc/picstead/mqtt-password"
   areas = ["shared"]
   folder = "/var/lib/picstead/readings"
   ```

   Leave out `user` and `password_file` if the broker needs none. `areas` names the areas whose meters are passed on. Everybody with access to the broker can read them.

3. Start sending and the service:

   ```sh
   sudo systemctl enable --now picstead-publish.path picstead-publish.timer
   sudo systemctl restart picstead
   ```

Each meter gets two topics, which the broker keeps:

| Topic | Content |
| --- | --- |
| `picstead/meters/power/12345678/1_8_0/value` | Reading, in kWh for electricity and m³ for gas and water |
| `picstead/meters/power/12345678/1_8_0/date` | When the photo was taken, as `2027-08-14T15:30:00` |

The parts are the kind (`power`, `gas` or `water`), the number of the meter, and for bidirectional meters the register. Uncertain readings and those that do not fit to the others are only sent after somebody has confirmed or corrected them under “Meters”. Older readings are not sent. Home automation records the time when a value arrives, not that of the photo, which is why the date has a topic of its own.

`journalctl -u picstead-publish` shows whether it works. If the broker cannot be reached, Picstead tries again every 15 minutes.

## Moving expensive steps elsewhere

A PC can compute previews, people, contents and videos much faster than the Pi. This is worthwhile above all when indexing for the first time. The PC only reads the originals and puts finished results into a handover folder on the storage. The next run on the Pi checks and uses them. If the PC is off, the Pi computes them itself.

**On the storage,** create a folder of its own outside of the photos and two accounts: The PC may read the photos and only write to the handover folder. The account of the Pi may only read it. It is best to hand over only shared folders, because the handover folder contains previews and features of faces.

**On the PC,** install [uv](https://docs.astral.sh/uv/) and, for videos, [FFmpeg](https://ffmpeg.org/), download this repository and create a file `helper.toml` outside of it. Here is an example for Windows:

```toml
[storage]
library = 'C:\Picstead\index'
service = 'C:\Picstead\accounts'

[helper]
folder = '\\nas.example.org\handover'

[faces]
enabled = true
minutes = 600

[contents]
enabled = true
minutes = 600

[[areas]]
id = "shared"
name = "Shared"
path = '\\nas.example.org\photos\shared'
members = []
```

In the folder `backend`, download the models once and then start the helper. Next time, it continues where it stopped, so it also suits the task scheduler:

```sh
uv sync --no-default-groups --extra models
uv run --no-sync picstead --config C:\Picstead\helper.toml models
uv run --no-sync picstead --config C:\Picstead\helper.toml assist
```

**On the Pi,** connect the handover folder and switch on the section `[helper]` in the configuration:

```sh
sudo cp deploy/mnt-handover.mount /etc/systemd/system/
sudoedit /etc/systemd/system/mnt-handover.mount
sudoedit /etc/picstead/smb-credentials-handover   # as in step 2, also chmod 600
sudoedit /etc/picstead/config.toml
sudo systemctl daemon-reload
```

With `only = true`, the Pi leaves people, contents and the conversion of old videos entirely to the PC. Even then, it needs `picstead models` once. Both devices need the same version of Picstead. After a new installation of the Pi, `picstead assist --again` hands over everything once more.

## Sorting photos into folders

Under “Tasks”, “Sort into folders”, the app shows which photos would move into which folders. Picstead may only really move them after three steps, which are only possible on the device itself. **Make a backup before and [try](#trying-to-restore) to restore it.** It is best to start with a folder for tests that contains copies.

1. **The right to write in exactly one folder.** On the storage, create a second account that may only write in the folder for tests. Its credentials go into a file of their own:

   ```sh
   sudo install -m 0600 /dev/null /etc/picstead/smb-credentials-test
   sudoedit /etc/picstead/smb-credentials-test   # username= and password= as in step 2
   sudo cp /etc/systemd/system/mnt-photos.mount /etc/systemd/system/mnt-photos-test.mount
   sudoedit /etc/systemd/system/mnt-photos-test.mount
   ```

   Change this in the new file, everything else stays:

   - add `/test` to `What=` and `Where=`, for example `//nas.example.org/photos/test` and `/mnt/photos/test`
   - replace `ro` by `rw` at the start of `Options=`
   - `credentials=/etc/picstead/smb-credentials-test`, `file_mode=0640` and `dir_mode=0750`

   If the folder has another name, the name of the file has to match as well. `systemd-escape -p --suffix=mount /mnt/photos/test` prints the right one.

2. **Let the run write there.** Enter this with `sudo systemctl edit picstead-run`:

   ```ini
   [Unit]
   Wants=mnt-photos-test.mount
   After=mnt-photos-test.mount

   [Service]
   ReadWritePaths=-/mnt/photos/test
   ```

3. **Allow it for the area.** Name the `id` of the area in the configuration. If it was created in the app, `sudo grep '"id"' /var/lib/picstead/settings/areas.json` shows it.

   ```toml
   [sorting]
   areas = ["test"]
   ```

   ```sh
   sudo systemctl daemon-reload
   sudo systemctl restart picstead
   ```

Then the preview can be confirmed, also for single folders only. The next run moves the files, `picstead run` does so at once. Until then, the request can be withdrawn, after that it can be undone.

- **Nothing is overwritten or deleted.** If a name is taken at the destination or the file has changed, it stays, and the app gives the reason.
- **Files for another area:** A photo that somebody moved to another area in the app still has its file in the old folder. If `[sorting]` names both areas and the run may write in both, the page also offers to move these files. If the areas are on different drives or shares, the run copies each file, reads the copy again, compares it, and only then removes the original. Photos in the trash stay. “Undo move” only brings the files back. In the app, the photos stay in their new area.
- **Trips and outings** without an album are offered on the same page. Saved as an album, they get a folder of their own.
- **Whole folders** of one trip or event can move to their year, for example `Hallstatt` to `2027/Hallstatt`. Choose this in the preview.
- **Other folders with a name** such as “Scans Grandma” stay as they are at first. If their photos should go into the folders for months too, open “Also sort folders with a name” in the preview and choose the folders.
- **Old folders stay**, even if they are empty.
- **Other programs** do not notice the move. If a phone backs up its photos into the same folder, it may upload them again afterwards. Try this with a few photos first.
- **Switching it off again:** Remove the section `[sorting]` and restart the service.

### If the run may not write

The app says “The run may not write to this folder” if one of two rights is missing: that of the file system, or that of systemd. The request keeps waiting, so nothing has to be confirmed again. For a network share, check `systemctl status mnt-photos-test.mount` and go through steps 1 and 2 [above](#sorting-photos-into-folders).

For a folder on the Pi itself or on a disk, here `/mnt/photos/test`:

1. Give the files to the run. Repeat this after copying photos with `sudo`, because the copies belong to `root`.

   ```sh
   sudo chown -R picstead-run:picstead /mnt/photos/test
   sudo chmod -R u+rwX,g+rX /mnt/photos/test
   ```

2. Let systemd allow it. Enter this with `sudo systemctl edit picstead-run`:

   ```ini
   [Service]
   ReadWritePaths=-/mnt/photos/test
   ```

3. Check both and start a run. The first command has to name the folder, the second one must not print anything.

   ```sh
   systemctl show picstead-run -p ReadWritePaths
   sudo -u picstead-run find /mnt/photos/test -type d ! -writable
   picstead run
   ```

Folders below `/home` do not work, because the run cannot see them. On disks with exFAT or NTFS, `chown` does nothing. There, `uid=picstead-run,gid=picstead` among the options in `/etc/fstab` gives the files to the run.

## Emptying the trash

The trash of the app only hides photos. A photo can only be deleted for good when it has been in there for 30 days and the configuration allows it for its area. **A deleted file only comes back from the backup.**

1. The run needs the right to write as for [sorting](#sorting-photos-into-folders), steps 1 and 2. If you have set this up already, skip this.
2. Name the area in the configuration and run `sudo systemctl restart picstead` afterwards:

   ```toml
   [trash]
   areas = ["test"]
   ```

   The permission for sorting is not enough, nor the other way round.

3. Confirm the deletion in the app under “Tasks”, “Trash”. The next run deletes the files, `picstead run` does so at once.

- **Until the run,** the request can be withdrawn. Restoring a single photo takes it out of the request.
- **In case of doubt, a file stays.** The run reads each file completely before and only deletes it if it is still exactly the confirmed one.
- **Folders stay**, even if they are empty.
- **If a deleted file comes back**, for example from the backup or because a phone uploads it again, it is in the trash of the app again. It is only deleted when somebody restores it, puts it into the trash again and confirms the deletion 30 days later.
- **A trash of the storage itself** may keep the files. Space then only becomes free when that one is emptied as well.

## Importing photos from Google Photos and iCloud

The run compares an export with the library, and the app shows what is new, duplicate or already deleted. Only after a confirmation does the next run copy what is missing. The export never changes, and existing files stay as they are.

1. **Get the export.** With Google, choose only “Google Photos” in [Takeout](https://takeout.google.com), with Apple, request a copy of the photos at [privacy.apple.com](https://privacy.apple.com).
2. **Store it.** Unpack all archives of an export into the same folder, like this:

   ```text
   /mnt/import/           the folder from the configuration
     test/                the id of the area into which the photos should go
       google-2027/       an export, choose any name
         Takeout/…
   ```

   The folder needs as much space as the export and may not lie in any area. The user `picstead-run` has to be able to read it, nothing more. The JSON files of Google are part of it, they contain date and place.

3. **Let it write.** The run needs the right to write in the area as for [sorting](#sorting-photos-into-folders), steps 1 and 2.
4. **Allow it** and run `sudo systemctl restart picstead` afterwards:

   ```toml
   [import]
   folder = "/mnt/import"
   areas = ["test"]
   ```

5. The next run checks the export. For each photo, this takes about as long as indexing, so several nights with many photos. Then the result waits for a confirmation in the app under “Tasks”, “Import”.

- **The destination** is the folder `Import/<name of the export>` in the area. Albums keep their folder in there. Everything else can be [sorted](#sorting-photos-into-folders) afterwards.
- **Not copied** are identical files, versions of existing photos that are as large or smaller, and everything that is deleted or in the trash of the app. If the version in the export is larger, it is added, and somebody decides under “Duplicate photos” which one stays.
- **Other formats** such as TIFF are unknown to Picstead. They stay in the export, and the app gives their number.
- **Undoing** works with the trash. The album with the name of the export or the single albums show what was added.
- **Cancelling** is possible at any time. What has been copied stays. An interrupted import continues in the next run.
- **Date and place from Google Photos** only count if the photo itself, its name and the video say nothing. This also applies to photos that were there already.
- **Keep the export** until everything is checked. If the index is lost, the run can only read date and place of Google from the export again.
- **Not taken over** so far are descriptions, people and the assignment to albums if the photo was there already.

## Checking in advance what an import would add

If you have exported your photos from Google Photos or iCloud, you can compare the unpacked folder with the library. The command only reads and copies nothing:

```sh
picstead compare /mnt/export/takeout
picstead compare /mnt/export/takeout --csv > comparison.csv   # table with each file
```

| Result | Meaning |
| --- | --- |
| `known` | Exactly this file is there already |
| `version` | The photo is there already, as large or larger |
| `better` | The photo is there, but smaller than in the folder |
| `repeated` | Several times in the folder, with Google for example because of albums |
| `new` | Missing in the library |
| `unreadable` | Cannot be opened |

The user `picstead-run` has to be able to read the folder, and it may not lie in an area. For each unknown photo, the comparison takes about as long as indexing, so it is best to start with a month. It compares with all areas, also private ones, so the table should not get into other hands. Cropped or heavily edited photos count as new, and so do converted videos.

## Connecting AI programs (MCP)

Programs such as Claude can use this to search for photos and read details such as date, place, album and tags. They cannot change anything. The interface does not hand out pictures, coordinates, file names and names of people. What it delivers goes to the provider of the program.

1. In `/etc/picstead/config.toml`, set `enabled = true` and the address of the app in the section `[mcp]`, then run `sudo systemctl restart picstead`.
2. Create access in the app under “Account”, “AI access”. Each person chooses which of their areas it may read, and can revoke it at any time. The latest queries are also shown there.

**Claude Code:** Run the command shown there on your computer.

**Claude Desktop:** For addresses in the home network, it starts a small helper program. Install Python from 3.9 for this, copy [clients/picstead_mcp.py](../clients/picstead_mcp.py) to the computer and enter it in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "picstead": {
      "command": "python",
      "args": ["C:\\Picstead\\picstead_mcp.py"],
      "env": {
        "PICSTEAD_MCP": "https://photos.example.org/mcp",
        "PICSTEAD_TOKEN": "picstead_…"
      }
    }
  }
}
```

**Only in the home network:** The service refuses requests whose address is not from a private network. A VPN into your own router usually belongs to it. `networks` can narrow this down. Access does not work in the Claude app on the phone and on claude.ai, because they connect from the internet. If there is a tunnel or another proxy in front of Caddy, the service only sees its address. In this case, block `/mcp` there.

## Sharing albums by link

People without an account can see single albums through a link, for example the family after a trip. Everybody who may change photos can create such links on the page of an album. “Account” lists all of them, and each one can be withdrawn there.

A guest sees the photos of this one album as previews with at most 2016 pixels, without place and other metadata. Dates and descriptions only appear if this is chosen. Videos are left out. A link ends after a year at the latest and can have a password. It follows the album: Photos added later appear within a minute, and those removed, put into the trash or moved to another area disappear.

Guests never reach the service itself. It copies the previews of shared albums to `/var/lib/picstead/shared`, and `picstead-share.service` shows what is there. This program has a user of its own and sees no other photos, accounts or settings. All its addresses begin with `/s/`.

1. In the configuration, `address` is the address under which guests reach Picstead, usually that of the app:

   ```toml
   [sharing]
   enabled = true
   address = "https://photos.example.org"
   folder = "/var/lib/picstead/shared"
   port = 8421
   ```

2. Start both programs:

   ```sh
   sudo systemctl enable --now picstead-share
   sudo systemctl restart picstead
   ```

3. Extend the Caddyfile as in [deploy/Caddyfile.example](../deploy/Caddyfile.example). There, `handle /s/*` leads everybody to the program for guests, and everything else stays limited to home network and VPN. The two parts have to be in `handle` blocks as shown, otherwise `abort` also applies to guests. Then `sudo systemctl reload caddy`.

Up to here, links only work in the home network. To let guests in from outside, the port 443 of the router has to lead to the Pi, and the name of the address has to lead to the public address of the router. **Check this before you open the port, and again afterwards** with a phone without Wi-Fi and VPN: `https://photos.example.org/` must not open, and `https://photos.example.org/s/health` has to answer `{"status":"ok"}`. If the app itself opens from outside, close the port again. This happens if the router or another proxy replaces the address of the visitor by one from the home network.

Whoever has the link can pass it on, and a photo that somebody has seen can be saved. Withdrawing a link does not change that.

## Notifications on the phone

Picstead can report on phones and computers if the run has problems or the backup of the photos is too old. Only administrators get these two. Everybody can get a hint in the morning if there are photos of this day from earlier years.

The notifications pass through the service of the maker of the browser, that is Google, Apple, Mozilla or Microsoft. They are encrypted and only say what they are about, without names, places or photos. The maker sees when a device gets one, and the contact from the configuration.

1. In the configuration, `contact` needs an address of yours:

   ```toml
   [notifications]
   enabled = true
   contact = "mailto:you@example.org"
   outbox = "/var/lib/picstead/outbox"
   ```

2. Start sending and the service:

   ```sh
   sudo systemctl enable --now picstead-send.path picstead-send.timer
   sudo systemctl restart picstead
   ```

3. On each device, open “Account”, choose the kinds under “Notifications” and switch them on. On an iPhone or iPad, add Picstead to the Home Screen first and open it from there. “Send a test” shows whether it works.

The service itself still has no access to the internet. It leaves the notifications in the folder `outbox`, and `picstead-send.service` takes them from there. This program sees neither photos nor accounts. Without a connection, it tries again every 15 minutes for twelve hours. If the Pi is switched off or the service does not run, no notification can come.

## Backup

Previews can be created again. Accounts, configuration, numbers of photos and everything entered by hand, for example favorites, cannot.

```sh
sudo systemctl stop picstead
sudo sh -c 'umask 077; tar -czf /root/picstead-backup.tar.gz -C / \
  etc/picstead var/lib/picstead/service var/lib/picstead/settings var/lib/picstead/library/published'
sudo systemctl start picstead
```

The file also contains the password of the share. It belongs in a protected place on another device.

To restore it, install Picstead, unpack the backup and use the latest state as the main database:

```sh
sudo systemctl stop picstead
sudo tar -xzf /root/picstead-backup.tar.gz -C /
sudo sh -c 'cd /var/lib/picstead/library &&
  cp "$(ls published/library-*.db | tail -n 1)" library.db &&
  chown -R picstead-run:picstead . &&
  chown -R picstead-service:picstead ../service ../settings'
picstead run
sudo systemctl start picstead
```

### Reminding of the backup of the photos

Another program backs up the photos themselves, best to an external disk. Picstead can warn if this does not happen. For this, the program has to change a file after each success that the service can see, for example in a script:

```sh
rsync -a /volume1/photo/ /volumeUSB1/photo/ && touch /volume1/entries/backup-ok
```

In the configuration:

```toml
[backup]
file = "/mnt/entries/backup-ok"
days = 8
```

If the file is older than eight days, a warning appears in the app. Only a trial shows whether the backup can really be restored.

### Trying to restore

1. Use the backup program to restore a folder to **another** location, for example a year to `/mnt/restored`. Not over the existing photos. Best take a folder that has not changed since the backup, and the whole folder.
2. Compare it on the Pi. The command only reads the restored folder and compares checksums with the index:

   ```sh
   picstead check-backup /mnt/restored
   ```

3. Then the result is also in the app under “Administration”. Delete the folder again.

The user `picstead-run` has to be able to read the folder. It does not matter how deep it lies, Picstead finds the matching part of the library itself and names it.

The trial only **passes** if the folder is complete and each file matches the library. Otherwise:

- **Different content** under the same name means: The backup is damaged, or somebody has changed the photo since the backup. Look at both files.
- **Missing files** were added after the backup, or the folder was only restored in part. In the second case, restore it again.
- **Unknown files** are not in the library any more, or the run has not indexed them yet. In this case, start `picstead run` first.

The command shows the first ten names for each, `--all` shows all of them.

Do not let the folder lead to the originals in a second way, such as another share. Picstead would then compare the originals with themselves.

## If something does not work

| Sign | Next step |
| --- | --- |
| The run does not start | `systemctl status picstead-run mnt-photos.mount`. Usually the share cannot be reached. |
| The log says that entries from another installation stay as they are | Execute `picstead read-entries`, see [Entries next to the photos](#entries-next-to-the-photos). |
| Sorting says that the run may not write | See [If the run may not write](#if-the-run-may-not-write). The request stays and follows in the next run. |
| The run reports an error | `journalctl -u picstead-run -n 50` |
| Many photos are missing at once | Check whether the folder is connected completely. If they were really removed: `picstead run --accept-missing` |
| Videos do not play, photos stay blurry when zooming | `sudo systemctl start mnt-photos.mount`. Then check with `sudo -u picstead-service ls /mnt/photos` whether the service may read. |
| An old video has no playable version yet | Videos are converted at the end of the run. `journalctl -u picstead-run` shows the state. |
| “Account” says that the copy does not work | `sudo systemctl start mnt-entries.mount`. Then the service tries again within ten minutes. |
| The app cannot be reached | `systemctl status picstead` and `journalctl -u picstead -n 50` |
| A shared link does not open | `systemctl status picstead-share`, then `curl http://127.0.0.1:8421/s/health` on the Pi. If this works, the Caddyfile or the router is the reason. |
| A test notification does not arrive | `journalctl -u picstead-send -n 20`. Without any lines, `systemctl status picstead-send.path` shows whether sending is switched on. |
| Signing in works, but the form appears again | The page was opened without HTTPS. |

## What the services may do

| | Service | Nightly run |
| --- | --- | --- |
| User | `picstead-service` | `picstead-run` |
| Photos | only read | only read |
| Copy of entries by hand | read and write | only read, if the rights allow it |
| Index and previews | only read | read and write |
| Accounts, sessions and log of changes | read and write | no access |
| Results of another computer | not needed | only read |
| Storage locations from the app | read and write | only read |
| Password of the share | no access | no access |
| Network | only on the Pi itself | none |

If [notifications](#notifications-on-the-phone) are switched on, `picstead-send.service` may use the internet. It runs as `picstead-service`, but of all data it only sees the folder with the encrypted notifications.

If [sharing by link](#sharing-albums-by-link) is switched on, `picstead-share.service` shows the copies of shared previews to guests. It has the user `picstead-share`, can read only these copies and the program itself, and change nothing.

If [meter readings are passed on](#passing-readings-on-to-home-automation), `picstead-publish.service` may reach the home network, but not the internet. Of all data, it only sees the newest readings.

Programs for images and FFmpeg run within the nightly run and therefore have no network either. The system connects the share, not the run.

## Removing

```sh
sudo systemctl disable --now picstead.service picstead-run.timer picstead-run.path \
  picstead-send.timer picstead-send.path picstead-share.service \
  picstead-publish.timer picstead-publish.path
sudo rm -r /opt/picstead /usr/local/bin/picstead /etc/systemd/system/picstead*
sudo systemctl daemon-reload
```

Configuration and data stay in `/etc/picstead` and `/var/lib/picstead` until you delete them yourself.
