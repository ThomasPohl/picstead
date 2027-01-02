/** The German texts by their English ones, see i18n.ts. Grouped by the file that uses them first. */
export const de = {
  // access.tsx
  Overview: "Überblick",
  "Searched photos": "Bilder gesucht",
  "Details of a photo": "Angaben zu einem Bild",
  "Listed albums": "Alben aufgelistet",
  "AI access": "KI-Zugang",
  "With this, AI programs such as Claude can search for photos in the home network and read details such as date, place and album. These details go to the provider of the program, photos do not.":
    "KI-Programme wie Claude können damit im Heimnetz Bilder suchen und Angaben wie Datum, Ort und Album lesen. Diese Angaben gehen an den Anbieter des Programms, Bilder nicht.",
  "Last used: {date}": "Zuletzt benutzt: {date}",
  "Not used yet": "Noch nicht benutzt",
  "Latest queries": "Letzte Abfragen",
  ", {photos} read": ", {photos} gelesen",
  result: "Treffer",
  results: "Treffer",
  Revoke: "Widerrufen",
  "Name of the program": "Name des Programms",
  "e.g. Claude on the PC": "z. B. Claude am PC",
  "Create access": "Zugang anlegen",
  "“{text}”": "„{text}“",
  "The key appears only now.": "Der Schlüssel erscheint nur jetzt.",
  "It is as good as a password.": "Er gilt wie ein Passwort.",
  Key: "Schlüssel",
  "Command for Claude Code": "Befehl für Claude Code",
  "Setup for Claude Desktop, in the manual": "Einrichtung für Claude Desktop in der Anleitung",
  Done: "Fertig",
  Copied: "Kopiert",
  "Tap to copy": "Zum Kopieren antippen",

  // admin-page.tsx
  Administration: "Verwaltung",
  Account: "Konto",
  "Backup of the photos": "Backup der Fotos",
  "No trial restore checked yet. Restore a folder from the backup for this and start on the device: picstead check-backup FOLDER":
    "Noch keine Probe-Rücksicherung geprüft. Hole dafür einen Ordner aus dem Backup zurück und starte auf dem Gerät: picstead check-backup ORDNER",
  "Enter your password to make changes": "Zum Ändern dein Passwort eingeben",
  Unlock: "Entsperren",
  Indexing: "Indexierung",
  "Requested. The run is about to start.": "Angefordert. Der Lauf beginnt gleich.",
  "No run has finished yet.": "Noch kein Lauf beendet.",
  Progress: "Fortschritt",
  "The requested run has not started. Maybe picstead-run.path is missing on the device.":
    "Der angeforderte Lauf hat nicht begonnen. Auf dem Gerät fehlt vielleicht picstead-run.path.",
  "Open the manual": "Anleitung öffnen",
  "Index now": "Jetzt einlesen",
  "Earlier runs": "Frühere Läufe",
  Log: "Protokoll",
  "Also show ordinary messages": "Auch gewöhnliche Meldungen zeigen",
  "No problems.": "Keine Probleme.",
  "Messages of the run": "Meldungen des Laufs",
  "A file in an area that you do not belong to":
    "Eine Datei in einem Bereich, zu dem du nicht gehörst",
  "Changes to the administration": "Änderungen der Verwaltung",
  "None yet.": "Noch keine.",
  Users: "Benutzer",
  "May manage. ": "Darf verwalten. ",
  "Last active: {date}": "Zuletzt aktiv: {date}",
  "Not signed in": "Nicht angemeldet",
  Close: "Schließen",
  Change: "Ändern",
  "Create user": "Benutzer anlegen",
  "At least": "Mindestens",
  characters: "Zeichen",
  Name: "Name",
  "First password": "Erstes Passwort",
  "May manage Picstead": "Darf Picstead verwalten",
  "Afterwards, you choose at the storage locations which photos this person sees. They can change their password themselves under “Account”.":
    "Welche Bilder die Person sieht, legst du danach bei den Speicherorten fest. Ihr Passwort kann sie unter „Konto“ selbst ändern.",
  Cancel: "Abbrechen",
  Create: "Anlegen",
  "New password": "Neues Passwort",
  "A new password signs": "Ein neues Passwort meldet",
  "out on all devices.": "auf allen Geräten ab.",
  Delete: "Löschen",
  "Delete {name} for good? Photos are kept.":
    "{name} endgültig löschen? Bilder bleiben erhalten.",
  Save: "Speichern",
  No: "Nein",
  "Yes,": "Ja,",
  "Storage locations": "Speicherorte",
  "Each storage location is a folder with photos. Only the chosen people see them, and only they can change the storage location.":
    "Jeder Speicherort ist ein Ordner mit Bildern. Nur die ausgewählten Personen sehen sie, und nur sie können den Speicherort ändern.",
  Nobody: "Niemand",
  "The configuration file defines them. They cannot be changed here.":
    "Die Konfigurationsdatei legt sie fest. Hier lassen sie sich nicht ändern.",
  "Add storage location": "Speicherort hinzufügen",
  "For new storage locations, the configuration file has to allow a folder with photo_roots.":
    "Für neue Speicherorte muss die Konfigurationsdatei mit photo_roots einen Ordner freigeben.",
  "Folder:": "Ordner:",
  "not chosen yet": "noch nicht gewählt",
  "Choose another folder": "Anderen Ordner wählen",
  "Who sees the photos?": "Wer sieht die Bilder?",
  "Without yourself, you cannot change it any more afterwards.":
    "Ohne dich selbst kannst du ihn danach nicht mehr ändern.",
  Remove: "Entfernen",
  "Remove {name} from Picstead? The files stay where they are.":
    "{name} aus Picstead entfernen? Die Dateien bleiben, wo sie sind.",
  "New photos appear after the next run.": "Neue Bilder erscheinen nach dem nächsten Lauf.",
  All: "Alle",
  "Choose folder": "Ordner wählen",
  Back: "Zurück",
  "Take this one": "Diesen nehmen",
  "No folders in here.": "Keine Ordner darin.",
  "Change password": "Passwort ändern",
  "Current password": "Bisheriges Passwort",
  "You then have to sign in again on all devices. Access for AI programs ends.":
    "Danach meldest du dich auf allen Geräten neu an. Zugänge für KI-Programme enden.",

  // admin.ts
  "Please enter your password again above.": "Bitte gib oben dein Passwort noch einmal ein.",
  "The password is wrong.": "Das Passwort stimmt nicht.",
  "This name exists already.": "Diesen Namen gibt es schon.",
  "The name or the password is not allowed. A password needs 10 characters.":
    "Der Name oder das Passwort ist nicht erlaubt. Ein Passwort braucht 10 Zeichen.",
  "This is not possible with your own account.": "Das geht nicht mit dem eigenen Konto.",
  "A chosen person does not exist any more.": "Eine ausgewählte Person gibt es nicht mehr.",
  "Only the people who see the storage location can change it.":
    "Nur die Personen, die den Speicherort sehen, können ihn ändern.",
  "This folder is not allowed for photos.": "Dieser Ordner ist nicht für Bilder freigegeben.",
  "The folder overlaps with another storage location.":
    "Der Ordner überschneidet sich mit einem anderen Speicherort.",
  "Picstead uses this folder itself.": "Diesen Ordner benutzt Picstead selbst.",
  "The folder cannot be reached at the moment.": "Der Ordner ist gerade nicht erreichbar.",
  "This does not exist any more. Please reload the page.":
    "Das gibt es nicht mehr. Bitte lade die Seite neu.",
  "A run is active already.": "Es läuft schon ein Lauf.",
  "The configuration file does not allow this.": "Das lässt die Konfigurationsdatei nicht zu.",
  " from {names}": " aus {names}",
  " and ": " und ",
  "file{where} matches the library.": "Datei{where} stimmt mit dem Bestand überein.",
  "files{where} match the library.": "Dateien{where} stimmen mit dem Bestand überein.",
  "Trial restore of {date} passed: {files}": "Probe-Rücksicherung vom {date} bestanden: {files}",
  "Trial restore of {date} failed: {files}":
    "Probe-Rücksicherung vom {date} nicht bestanden: {files}",
  "file has different content.": "Datei hat einen anderen Inhalt.",
  "files have different content.": "Dateien haben einen anderen Inhalt.",
  "file cannot be read.": "Datei lässt sich nicht lesen.",
  "files cannot be read.": "Dateien lassen sich nicht lesen.",
  "file from the same folders is missing in the restored copy.":
    "Datei aus denselben Ordnern fehlt in der Rücksicherung.",
  "files from the same folders are missing in the restored copy.":
    "Dateien aus denselben Ordnern fehlen in der Rücksicherung.",
  "file is unknown to Picstead.": "Datei ist Picstead unbekannt.",
  "files are unknown to Picstead.": "Dateien sind Picstead unbekannt.",
  "User created": "Benutzer angelegt",
  "User deleted": "Benutzer gelöscht",
  "Password set anew": "Passwort neu gesetzt",
  "Administration allowed": "Verwaltung erlaubt",
  "Administration withdrawn": "Verwaltung entzogen",
  "Deleting allowed": "Löschen erlaubt",
  "Deleting forbidden": "Löschen verboten",
  "May delete photos": "Darf Bilder löschen",
  "May change photos": "Darf Bilder ändern",
  "Without this right, the person can only view, search, share and download photos.":
    "Ohne dieses Recht kann die Person Bilder nur ansehen, suchen, teilen und herunterladen.",
  "May only view. ": "Darf nur ansehen. ",
  "Changing allowed": "Ändern erlaubt",
  "Changing forbidden": "Ändern verboten",
  "May not delete. ": "Darf nicht löschen. ",
  "Your account may not do this.": "Das darf dein Konto nicht.",
  "Meters switched on": "Zählerstände eingeschaltet",
  "Meters switched off": "Zählerstände ausgeschaltet",
  "Sees meter readings": "Sieht Zählerstände",
  "Show me meter readings": "Zählerstände anzeigen",
  "Storage location added": "Speicherort hinzugefügt",
  "Storage location changed": "Speicherort geändert",
  "Storage location removed": "Speicherort entfernt",
  "Run requested": "Lauf angefordert",
  "Looks for new files": "Sucht neue Dateien",
  "Sorts files into folders": "Sortiert Dateien ein",
  "Empties the trash": "Leert den Papierkorb",
  "Imports photos from an export": "Übernimmt Bilder aus einem Export",
  "Checks an export": "Prüft einen Export",
  "Reads files": "Liest Dateien ein",
  "Writes entries next to the photos": "Schreibt Eingaben zu den Fotos",
  "Assigns places and dates": "Ordnet Orte und Daten zu",
  "Compares similar photos": "Vergleicht ähnliche Bilder",
  "Checks the sharpness": "Prüft die Schärfe",
  "Reads metadata": "Liest Metadaten",
  "Looks for faces": "Sucht Gesichter",
  "Recognizes contents": "Erkennt Bildinhalte",
  "Reads meters": "Liest Zählerstände",
  "Converts videos": "Wandelt Videos um",
  "Hands over results": "Übergibt Ergebnisse",
  "Gets ready": "Bereitet sich vor",
  " in {area}": " in {area}",
  ": {number} of {total}": ": {number} von {total}",
  "Run active. {step}{where}{how}": "Lauf aktiv. {step}{where}{how}",
  "{when}: complete": "{when}: vollständig",
  "{when}: some files follow in the next run":
    "{when}: einige Dateien folgen beim nächsten Lauf",
  "{when}: with problems, see the log": "{when}: mit Problemen, siehe Protokoll",

  // albums-page.tsx
  Albums: "Alben",
  Collections: "Sammlungen",
  "Search for an album": "Album suchen",
  "No album found.": "Kein Album gefunden.",
  "No albums yet. They come from folders with a name, or from “Select” among the photos.":
    "Noch keine Alben. Sie entstehen aus Ordnern mit einem Namen oder über „Auswählen“ bei den Fotos.",
  item: "Aufnahme",
  items: "Aufnahmen",
  "Own albums": "Eigene Alben",
  "Without date": "Ohne Datum",

  // app.tsx
  "Try again": "Erneut versuchen",
  Password: "Passwort",
  "Sign in": "Anmelden",
  Photos: "Fotos",
  "No connection. You see the state of {date}. Changes need a connection.":
    "Keine Verbindung. Du siehst den Stand vom {date}. Änderungen gehen erst wieder mit Verbindung.",
  "No photos yet.": "Noch keine Bilder.",
  Areas: "Bereiche",
  "Users, storage locations and log": "Benutzer, Speicherorte und Protokoll",
  "Place data:": "Ortsdaten:",
  "Signed-in devices of {user}": "Angemeldete Geräte von {user}",
  "This device": "Dieses Gerät",
  "Sign out": "Abmelden",

  // area-dialog.tsx
  "You and {names}": "Du und {names}",
  "Only you": "Nur du",
  "Already in “{name}”.": "Schon in „{name}“.",
  "{changed} now in “{name}”.": "{changed} jetzt in „{name}“.",
  "Who should see this?": "Wer soll das sehen?",
  "This applies in the app at once, also to copies of the same photo. The file stays in its folder until somebody also moves it under “Sort into folders”, if this is allowed. Whoever can open the folder on the storage still sees it there. What another device has loaded already disappears there with its next update.":
    "Das gilt sofort in der App, auch für Kopien desselben Bilds. Die Datei bleibt in ihrem Ordner, bis jemand sie unter „Einsortieren“ ebenfalls verschiebt, sofern das erlaubt ist. Wer den Ordner auf dem Datenspeicher öffnen kann, sieht sie dort weiter. Was ein anderes Gerät schon geladen hat, verschwindet dort erst beim nächsten Abgleich.",

  // cameras-page.tsx
  "{camera} saved.": "{camera} gespeichert.",
  Cameras: "Kameras",
  "Who took photos with what? The name applies to all photos of the camera, or only to a period if you like.":
    "Wer hat womit fotografiert? Der Name gilt für alle Bilder der Kamera, auf Wunsch nur für einen Zeitraum.",
  "No photos with a known camera yet.": "Noch keine Bilder mit einer bekannten Kamera.",
  "{camera}: assign person": "{camera}: Person zuordnen",
  Assign: "Zuordnen",
  "{first} to {last}": "{first} bis {last}",
  "from {since}": "ab {since}",
  "until {until}": "bis {until}",
  From: "Ab",
  Until: "Bis",
  "The end is before the start.": "Das Ende liegt vor dem Anfang.",
  "Without dates, the name always applies. An empty name removes the assignment.":
    "Ohne Datum gilt der Name immer. Ein leerer Name entfernt die Zuordnung.",
  "Another person": "Weitere Person",

  // caption-dialog.tsx
  Description: "Beschreibung",
  "What does it show?": "Was ist zu sehen?",
  "The search also finds the photo by this text. The file remains unchanged.":
    "Die Suche findet das Bild auch über diesen Text. Die Datei bleibt unverändert.",
  "Remove own description": "Eigene Beschreibung entfernen",

  // cleanup.tsx
  "Not everything was saved. Please try again.":
    "Nicht alles wurde gespeichert. Bitte versuche es noch einmal.",
  copy: "Kopie",
  copies: "Kopien",
  "{what} in the trash.": "{what} im Papierkorb.",
  "All versions stay.": "Alle Fassungen bleiben.",
  "Clean up": "Aufräumen",
  Tasks: "Aufgaben",
  "The trash only hides photos. The files stay on the storage until somebody deletes them there for good.":
    "Der Papierkorb blendet Bilder nur aus. Die Dateien bleiben auf dem Datenspeicher, bis jemand sie dort endgültig löscht.",
  Undo: "Rückgängig",
  "Exact duplicates": "Exakte Duplikate",
  "No duplicates found.": "Keine Duplikate gefunden.",
  "present more than once": "mehrfach vorhanden",
  "Other versions": "Andere Fassungen",
  "The same photo in another file, for example smaller or converted. The best version comes first.":
    "Dasselbe Bild in einer anderen Datei, etwa verkleinert oder umgewandelt. Die beste Fassung steht oben.",
  "No other versions found.": "Keine anderen Fassungen gefunden.",
  "present in several versions": "in mehreren Fassungen da",
  "Sort out": "Aussortieren",
  "Suggestions that you look through one by one. Nothing happens on its own.":
    "Vorschläge, die du einzeln durchsiehst. Von selbst passiert nichts.",
  Trash: "Papierkorb",
  "The trash is empty.": "Der Papierkorb ist leer.",
  photo: "Bild",
  photos: "Bilder",
  ", the latest": ", die neuesten",
  "are shown.": "sind zu sehen.",
  "In the trash since {date}": "Im Papierkorb seit {date}",
  Restore: "Zurückholen",
  "Choose this one": "Dieses wählen",
  "Accept all suggestions": "Alle Vorschläge übernehmen",
  Compare: "Vergleichen",
  "Move the other to trash": "Andere in den Papierkorb",
  "Move {others} others to trash": "{others} andere in den Papierkorb",
  "Keep both": "Beide behalten",
  "Keep all": "Alle behalten",
  " The first {count} are shown.": " Die ersten {count} sind zu sehen.",
  "photo is": "Bild ist",
  "photos are": "Bilder sind",
  "{all} {what}.{shown} The chosen file is kept.":
    "{all} {what}.{shown} Behalten wird die ausgewählte Datei.",
  "Top folder": "Oberster Ordner",

  // collage-page.tsx
  "There are not enough photos for this at the moment.":
    "Dafür gibt es gerade nicht genug Bilder.",
  "This will not be suggested to you any more.": "Das wird dir nicht mehr vorgeschlagen.",
  Collage: "Collage",
  "Collage of {value} photos": "Collage aus {value} Bildern",
  "Other photos": "Andere Bilder",
  "Other layout": "Andere Anordnung",
  "All photos for this": "Alle Bilder dazu",
  "Do not suggest any more": "Nicht mehr vorschlagen",
  "The collage is made on this device. Share or download it to keep it.":
    "Die Collage entsteht auf diesem Gerät. Teile sie oder lade sie herunter, um sie zu behalten.",
  "Hidden suggestions": "Ausgeblendete Vorschläge",
  "Show again": "Wieder zeigen",

  // collage.ts
  "A trip": "Eine Reise",
  "Favorites {value}": "Favoriten {value}",

  // collections-page.tsx
  "Trip detected": "Reise erkannt",
  "Outing detected": "Ausflug erkannt",
  trip: "Reise",
  trips: "Reisen",
  " and more": " und weitere",
  View: "Ansehen",
  People: "Personen",
  "All collections": "Alle Sammlungen",

  // compare.tsx
  "Keep only this one": "Nur dieses behalten",
  "Compare two photos": "Zwei Bilder vergleichen",
  "Photo {value}": "Bild {value}",
  Next: "Nächstes",

  // date-conflicts-page.tsx
  "applies from now on": "gilt ab jetzt",
  "does not apply any more": "gilt nicht mehr",
  "Date of {changed} set.": "Datum von {changed} festgelegt.",
  "Conflicting date": "Widersprüchliches Datum",
  "Here, camera, file name or folder state very different days. Choose what is right. The files themselves remain unchanged.":
    "Hier nennen Kamera, Dateiname oder Ordner sehr verschiedene Tage. Wähle, was stimmt. Die Dateien selbst bleiben unverändert.",
  "{total} in {count}.": "{total} in {count}.",
  group: "Gruppe",
  groups: "Gruppen",
  "No date is in conflict.": "Kein Datum ist widersprüchlich.",
  Rules: "Regeln",
  "Remove rule: {rule}": "Regel entfernen: {rule}",
  "more group follows": "weitere Gruppe folgt",
  "more groups follow": "weitere Gruppen folgen",
  "afterwards.": "danach.",
  "Without folder": "Ohne Ordner",
  "Right date for {value}": "Richtiges Datum für {value}",
  "these items": "diese Aufnahmen",
  "Applies at the moment": "Gilt im Moment",
  "Settles {source}": "Klärt {source}",
  "Not possible as a rule": "Als Regel nicht möglich",
  "As a rule, also for all other and future items":
    "Als Regel, auch für alle anderen und künftigen Aufnahmen",
  " in “{area}”": " in „{area}“",
  "View one by one or shift the time": "Einzeln ansehen oder Uhrzeit verschieben",

  // date-conflicts.ts
  Camera: "Kamera",
  "File name": "Dateiname",
  "Video file": "Videodatei",
  "Google Photos": "Google Fotos",
  "Folder name": "Ordnername",
  "Modification date": "Änderungsdatum",
  "{from} to {to}": "{from} bis {to}",
  "{prefer} before {over}": "{prefer} vor {over}",

  // date-dialog.tsx
  "From the folder name": "Aus dem Ordnernamen",
  "From the file name": "Aus dem Dateinamen",
  "From the camera": "Von der Kamera",
  "Modification date of the file": "Änderungsdatum der Datei",
  "{what} with date {date}.": "{what} mit Datum {date}.",
  "Date of {what} changed.": "Datum von {what} geändert.",
  "This gives no possible date for any of these items.":
    "Das ergibt bei keiner dieser Aufnahmen ein mögliches Datum.",
  "There is no date there for these photos.": "Dort steht bei diesen Bildern kein Datum.",
  "Set date": "Datum festlegen",
  Year: "Jahr",
  "e.g. 1998": "z. B. 1998",
  Month: "Monat",
  unknown: "unbekannt",
  Day: "Tag",
  Time: "Uhrzeit",
  "Only the year is needed. The files themselves remain unchanged.":
    "Nur das Jahr ist nötig. Die Dateien selbst bleiben unverändert.",
  "Or use": "Oder übernehmen",
  "Remove own date": "Eigenes Datum entfernen",
  "Or shift the time": "Oder Uhrzeit verschieben",
  "In case the clock of the camera was wrong. The earliest item has":
    "Falls die Uhr der Kamera falsch ging. Die früheste Aufnahme hat",
  "Right would be": "Richtig wäre",
  "All {minutes}": "Alle {minutes}",
  Shift: "Verschieben",

  // dates.ts
  day: "Tag",
  days: "Tage",
  hour: "Stunde",
  hours: "Stunden",
  minute: "Minute",
  minutes: "Minuten",
  "{names} and {last}": "{names} und {last}",
  later: "später",
  earlier: "früher",

  // export.ts
  Video: "Video",
  Photo: "Foto",

  // format.ts
  video: "Video",
  videos: "Videos",
  "{year}, month unknown": "{year}, Monat unbekannt",
  "One year ago": "Vor einem Jahr",
  "{years} years ago": "Vor {years} Jahren",
  Picture: "Bild",
  "Unreadable picture": "Nicht lesbares Bild",
  " of {time} minutes": " von {time} Minuten",
  ", stack of {value} photos": ", Stapel mit {value} Bildern",
  "No index yet. The photos appear after the next run.":
    "Noch kein Index. Die Bilder erscheinen nach dem nächsten Lauf.",
  "As of {when}": "Stand: {when}",
  "As of {when}. Some files follow in the next run.":
    "Stand: {when}. Einige Dateien folgen beim nächsten Lauf.",
  "The run of {when} had a problem. This may be out of date.":
    "Der Lauf vom {when} hatte ein Problem. Der Stand kann veraltet sein.",
  "Last complete: {date}.": "Zuletzt vollständig: {date}.",
  "Own entries such as favorites cannot be backed up at the moment. {last}":
    "Eigene Eingaben wie Favoriten lassen sich gerade nicht sichern. {last}",
  "Own entries backed up: {date}": "Eigene Eingaben gesichert: {date}",
  "Own entries: no copy yet.": "Eigene Eingaben: noch keine Kopie.",
  "There is no sign of life yet from the backup of the photos.":
    "Vom Backup der Fotos gibt es noch kein Lebenszeichen.",
  "The latest backup of the photos is from {date}.":
    "Das letzte Backup der Fotos ist vom {date}.",
  "Backup of the photos: {date}": "Backup der Fotos: {date}",
  "The latest run was on {date}. New photos are therefore missing.":
    "Der letzte Lauf war am {date}. Neue Bilder fehlen deshalb.",
  "Android device": "Android-Gerät",
  "Windows PC": "Windows-PC",
  "Mac or iPad": "Mac oder iPad",
  "Linux device": "Linux-Gerät",
  "Unknown device": "Unbekanntes Gerät",
  "Picstead cannot be reached at the moment.": "Picstead ist gerade nicht erreichbar.",
  "The name or password is wrong.": "Name oder Passwort stimmt nicht.",
  "Too many attempts. Please wait {count}.": "Zu viele Versuche. Bitte {count} warten.",
  second: "Sekunde",
  seconds: "Sekunden",
  "That did not work. Please try again.":
    "Das hat nicht geklappt. Bitte versuche es noch einmal.",

  // gaps.tsx
  "without date": "ohne Datum",
  "with conflicting date": "mit widersprüchlichem Datum",
  "without place": "ohne Ort",
  "with estimated place": "mit geschätztem Ort",
  "What is still missing": "Was noch fehlt",
  "file is": "Datei ist",
  "files are": "Dateien sind",
  "not readable": "nicht lesbar",
  "All details are complete.": "Alle Angaben sind vollständig.",
  "less than 1%": "unter 1 %",

  // import-page.tsx
  Import: "Import",
  "Picstead compares exports from Google Photos or iCloud with your photos. Only when you confirm it does the next run copy what is missing. The export itself stays as it is.":
    "Picstead vergleicht Exporte aus Google Fotos oder iCloud mit deinen Bildern. Erst wenn du es bestätigst, kopiert der nächste Lauf, was fehlt. Der Export selbst bleibt, wie er ist.",
  Pause: "Anhalten",
  Withdraw: "Zurückziehen",
  "No export found. Unpack it into a folder of its own in {names} within the folder for imports. The next run checks it.":
    "Kein Export gefunden. Lege ihn entpackt in einen eigenen Ordner unter {names} im Ordner für Importe. Der nächste Lauf prüft ihn.",
  " or ": " oder ",
  "The configuration does not allow imports into your areas.":
    "Die Konfiguration erlaubt in deinen Bereichen keinen Import.",
  "For {area}. ": "Für {area}. ",
  "{checked} of {total} checked. The next run continues.":
    "{checked} von {total} geprüft. Der nächste Lauf macht weiter.",
  file: "Datei",
  files: "Dateien",
  "{total} checked.": "{total} geprüft.",
  "archive is not unpacked yet and is missing here.":
    "Archiv ist noch nicht entpackt und fehlt hier.",
  "archives are not unpacked yet and are missing here.":
    "Archive sind noch nicht entpackt und fehlen hier.",
  "Import {files}": "{files} übernehmen",
  "from {name}": "aus {name}",
  "Really import?": "Wirklich übernehmen?",
  "The next run copies {files} ({size}) to the area {area}, into the folder “Import/{name}”. Existing files stay as they are.":
    "Der nächste Lauf kopiert {files} ({size}) in den Bereich {area}, in den Ordner „Import/{name}“. Vorhandene Dateien bleiben, wie sie sind.",
  "If a version is larger than the existing one, both are there afterwards. Under “Duplicate photos” you decide which one stays.":
    "Ist eine Fassung größer als die vorhandene, liegen danach beide da. Unter „Doppelte Bilder“ entscheidest du, welche bleibt.",
  "Import now": "Übernehmen",

  // import-text.ts
  new: "neu",
  "larger than the existing version": "größer als die vorhandene Fassung",
  "already present exactly like this": "schon genauso vorhanden",
  "already present just as good or better": "schon gleich gut oder besser vorhanden",
  "several times in the export": "mehrfach im Export",
  "videos of Live Photos whose photo is already there":
    "Videos von Live Photos, deren Bild schon da ist",
  "deleted in the app": "in der App gelöscht",
  unreadable: "nicht lesbar",
  "already imported": "schon übernommen",
  "because something is in the way at the destination": "weil am Ziel etwas im Weg liegt",
  "because they are not in the export any more": "weil sie nicht mehr im Export liegen",
  "because they have changed in the meantime": "weil sie sich inzwischen geändert haben",
  "because the name or the folder is not allowed":
    "weil der Name oder der Ordner nicht erlaubt ist",
  "because somebody has withdrawn the request": "weil jemand den Auftrag zurückgezogen hat",
  "because the photo is in the trash": "weil das Bild im Papierkorb liegt",
  "because they are locked at the moment": "weil sie gerade gesperrt sind",
  "The run may not write to this folder.": "Der Lauf darf in diesem Ordner nicht schreiben.",
  "How to allow it, in the manual": "So erlaubst du es (Anleitung)",
  "The folder or the export could not be reached.":
    "Der Ordner oder der Export war nicht erreichbar.",
  "The configuration does not allow the import here any more.":
    "Die Konfiguration erlaubt den Import hier nicht mehr.",
  "There is not enough space on the storage.": "Auf dem Datenspeicher ist nicht genug Platz.",
  "The result of the check has changed in the meantime. Please look at it again.":
    "Das Ergebnis der Prüfung hat sich inzwischen geändert. Bitte sieh es dir noch einmal an.",
  "A request is already waiting for this export.": "Für diesen Export wartet schon ein Auftrag.",
  "There is nothing to import.": "Es gibt nichts zu übernehmen.",
  "{number} × {value}": "{number}-mal {value}",
  "without extension": "ohne Endung",
  "{total} in the export because Picstead does not know the format: {names}.":
    "{total} im Export, weil Picstead das Format nicht kennt: {names}.",
  "file remains": "Datei bleibt",
  "files remain": "Dateien bleiben",
  "Import “{export}” of {date} ({user})": "Import „{export}“ vom {date} ({user})",
  "withdrawn, the next run cleans up.": "zurückgezogen, der nächste Lauf räumt auf.",
  "waits for the next run.": "wartet auf den nächsten Lauf.",
  "{copied} of {files} imported. The next run continues.":
    "{copied} von {files} übernommen. Der nächste Lauf macht weiter.",
  "{start}: not carried out.": "{start}: nicht ausgeführt.",
  "The check has had a different result in the meantime. Please confirm it again.":
    "Die Prüfung hatte inzwischen ein anderes Ergebnis. Bitte bestätige es neu.",
  "{start}: {copied} imported.": "{start}: {copied} übernommen.",
  "{damaged} different from the export after copying. Please check the storage.":
    "{damaged} nicht wie im Export angekommen. Bitte den Datenspeicher prüfen.",
  "{number} not imported {value}.": "{number} nicht übernommen, {value}.",
  "file was": "Datei wurde",
  "files were": "Dateien wurden",

  // info.tsx
  "By hand": "Von Hand",
  Folder: "Ordner",
  "All details": "Alle Angaben",
  "Close details": "Angaben schließen",
  "The details cannot be loaded at the moment.": "Die Angaben lassen sich gerade nicht laden.",
  "This is {name}.": "Das ist {name}.",
  "This face has no name.": "Dieses Gesicht hat keinen Namen.",
  "Name?": "Name?",
  "Who is this?": "Wer ist das?",
  "The name also applies to {others} with this face.":
    "Der Name gilt auch für {others} mit diesem Gesicht.",
  "other item": "andere Aufnahme",
  "other items": "andere Aufnahmen",
  "The name applies to this photo only. From the next run on, similar faces can follow.":
    "Der Name gilt nur für dieses Bild. Ab dem nächsten Lauf können ähnliche Gesichter folgen.",
  "No name": "Kein Name",
  Place: "Ort",
  "Probably {name}": "Vermutlich {name}",
  Unknown: "Unbekannt",
  "Estimated from other photos": "Geschätzt nach anderen Bildern",
  "Own place nearby": "Eigener Ort in der Nähe",
  "Set place": "Ort festlegen",
  "Name this place": "Diesen Ort benennen",
  "e.g. Home, Grandma's or School": "z. B. Zuhause, bei Oma oder Schule",

  // places-page.tsx
  "My places": "Eigene Orte",
  "Open a photo taken there and choose “Name this place” in its details. All photos around it then have this place.":
    "Öffne ein Bild, das dort aufgenommen wurde, und wähle in den Details „Diesen Ort benennen“. Alle Bilder im Umkreis haben dann diesen Ort.",
  "No own places yet.": "Noch keine eigenen Orte.",
  "“{name}” saved.": "„{name}“ gespeichert.",
  "“{name}” removed.": "„{name}“ entfernt.",
  "Change {name}": "{name} ändern",
  "within {distance}": "im Umkreis von {distance}",
  "Remove “{name}”?": "„{name}“ entfernen?",
  "The photos stay and show the town again.": "Die Bilder bleiben und zeigen wieder die Stadt an.",
  "only photos chosen by hand": "nur von Hand ausgewählte Bilder",
  "In the area {area}": "Im Bereich {area}",
  "Moved to the trash.": "In den Papierkorb verschoben.",
  "Afterwards, an import from Google Photos or iCloud does not bring them back.":
    "Ein Import aus Google Fotos oder iCloud holt sie danach nicht zurück.",
  Area: "Bereich",
  "The file still lies in “{area}”.": "Die Datei liegt weiter in „{area}“.",
  "Description saved.": "Beschreibung gespeichert.",
  "Own description removed.": "Eigene Beschreibung entfernt.",
  "In the file": "In der Datei",
  Add: "Hinzufügen",
  "Meter reading": "Zählerstand",
  "Not readable": "Nicht lesbar",
  "Read automatically": "Automatisch gelesen",
  Enter: "Eintragen",
  "Assigned to the camera": "Kamera zugeordnet",
  "Taken by": "Fotografiert von",
  "Set name": "Name festlegen",
  Tags: "Schlagwörter",
  "Remove tag {tag}": "Schlagwort {tag} entfernen",
  "All metadata": "Alle Metadaten",
  "Not read yet. They follow in one of the next runs.":
    "Noch nicht gelesen. Sie folgen in einem der nächsten Läufe.",
  "All metadata of the file ({count})": "Alle Metadaten der Datei ({count})",
  "{duration} minutes": "{duration} Minuten",
  "Visible, recognized automatically": "Zu sehen, automatisch erkannt",
  Coordinates: "Koordinaten",
  Lens: "Objektiv",
  Settings: "Einstellungen",
  File: "Datei",
  Size: "Größe",
  Taken: "Aufgenommen",
  ", applies": ", gilt",
  "Use this": "Diese Angabe verwenden",
  Album: "Album",
  "Open album": "Album öffnen",
  "Show on the map": "Auf der Karte zeigen",

  // language.tsx
  Language: "Sprache",

  // map-page.tsx
  "The map cannot be loaded at the moment.": "Die Karte lässt sich gerade nicht laden.",
  Map: "Karte",
  "Zoom in": "Vergrößern",
  "Zoom out": "Verkleinern",
  "No photos with a location yet.": "Noch keine Bilder mit Ortsangabe.",

  // memories.tsx
  "For you": "Für dich",
  "On this day": "An diesem Tag",

  // metadata.ts
  Photographer: "Fotograf",
  Brightness: "Helligkeit",
  City: "Stadt",
  "Color space": "Farbraum",
  Comment: "Kommentar",
  Copyright: "Copyright",
  Country: "Land",
  Created: "Erstellt",
  Program: "Programm",
  Changed: "Geändert",
  Digitized: "Digitalisiert",
  "Digital zoom": "Digitalzoom",
  Height: "Höhe",
  Width: "Breite",
  "Exposure compensation": "Belichtungskorrektur",
  "Exposure time": "Belichtungszeit",
  Aperture: "Blende",
  Flash: "Blitz",
  "Focal length": "Brennweite",
  "Focal length (35 mm)": "Brennweite (Kleinbild)",
  Altitude: "Höhe über dem Meer",
  "Date (UTC)": "Datum (UTC)",
  "Viewing direction": "Blickrichtung",
  Latitude: "Breitengrad",
  Longitude: "Längengrad",
  Speed: "Geschwindigkeit",
  "Time (UTC)": "Uhrzeit (UTC)",
  Headline: "Überschrift",
  Keywords: "Stichwörter",
  "Lens manufacturer": "Hersteller des Objektivs",
  Manufacturer: "Hersteller",
  Model: "Modell",
  Title: "Titel",
  "Time zone": "Zeitzone",
  Region: "Region",
  Rating: "Bewertung",
  Subject: "Thema",
  "Bit rate": "Bitrate",
  Codec: "Codec",
  "Frames per second": "Bilder pro Sekunde",
  Fired: "Ausgelöst",
  "Did not fire": "Nicht ausgelöst",

  // meters-page.tsx
  "{entry}: {amount} saved.": "{entry}: {amount} gespeichert.",
  "The photo does not count as a meter any more.": "Das Bild zählt nicht mehr als Zähler.",
  Meters: "Zähler",
  "No photos of meters yet. The nightly run recognizes and reads them.":
    "Noch keine Bilder von Zählern. Der nächtliche Lauf erkennt sie und liest sie ab.",
  "No meter readings yet. The nightly run reads them as soon as [meters] is switched on in the configuration.":
    "Noch keine Zählerstände. Der nächtliche Lauf liest sie ab, sobald [meters] in der Konfiguration eingeschaltet ist.",
  "To be clarified": "Noch zu klären",
  "A detail is still missing here. After that, these photos count in the history.":
    "Hier fehlt noch eine Angabe. Danach zählen diese Bilder im Verlauf mit.",
  "Kind unknown": "Art unbekannt",
  "Maybe ": "Vielleicht ",
  "The date is missing. It can be set in the photo under “All details”.":
    "Das Datum fehlt. Im Bild unter „Alle Angaben“ lässt es sich festlegen.",
  "Please confirm the register.": "Bitte das Zählwerk bestätigen.",
  "Hide photos with a meter reading in my timeline":
    "Bilder mit Zählerstand in meiner Zeitachse ausblenden",
  "Download as a table": "Als Tabelle herunterladen",
  "Meter readings {date}.csv": "Zählerstände {date}.csv",
  Meter: "Zähler",
  "+{amount}, {perDay} per day": "+{amount}, {perDay} pro Tag",
  "Does not fit the other readings. Please check.":
    "Passt nicht zu den anderen Ständen. Bitte prüfen.",
  "Not read with certainty. Please check.": "Nicht sicher gelesen. Bitte prüfen.",
  "Show all {count} readings": "Alle {count} Stände zeigen",
  "Show photo of {taken}": "Bild vom {taken} zeigen",
  "per day": "pro Tag",
  to: "bis",
  "{name}: consumption per day, at most {most}. Use the arrow keys to move through the periods.":
    "{name}: Verbrauch pro Tag, höchstens {most}. Mit den Pfeiltasten durch die Zeiträume.",
  "Photo of the meter, opens large": "Bild des Zählers, öffnet sich groß",
  Kind: "Art",
  "Please choose": "Bitte wählen",
  Register: "Zählwerk",
  "Only one": "Nur eines",
  Reading: "Stand",
  " in {unit}": " in {unit}",
  "{number} will be saved.": "Gespeichert wird {number}.",
  "Decimals follow a point, for example 24315.80.":
    "Die Nachkommastellen nach einem Komma, zum Beispiel 24315,80.",
  "Meter number, if known": "Zählernummer, falls bekannt",
  "This is not a meter": "Das ist kein Zähler",

  // meters.ts
  Electricity: "Strom",
  Gas: "Gas",
  Water: "Wasser",
  Consumption: "Bezug",
  "Consumption, tariff 1": "Bezug, Tarif 1",
  "Consumption, tariff 2": "Bezug, Tarif 2",
  "Feed-in": "Einspeisung",
  "Feed-in, tariff 1": "Einspeisung, Tarif 1",
  "Feed-in, tariff 2": "Einspeisung, Tarif 2",
  "please check": "bitte prüfen",
  Date: "Datum",
  "Meter number": "Zählernummer",
  Unit: "Einheit",
  Note: "Hinweis",

  // navigation.tsx
  Favorites: "Favoriten",
  Videos: "Videos",
  open: "offen",
  "Parts of the app": "Bereiche der App",
  Search: "Suche",

  // page-header.tsx
  "Back to {value}": "Zurück zu {value}",

  // faces-page.tsx
  "Faces of {name}": "Gesichter von {name}",
  "Tap all faces that are not {name}. Similar faces are next to each other.":
    "Tippe alle Gesichter an, die nicht {name} sind. Ähnliche Gesichter stehen nebeneinander.",
  "There are no faces of {name}.": "Es gibt keine Gesichter von {name}.",
  face: "Gesicht",
  faces: "Gesichter",
  "Face {number}": "Gesicht {number}",
  "{faces} without {name}.": "{faces} ohne {name}.",
  "{faces} with {name}.": "{faces} mit {name}.",
  "Assign to another person": "Anderer Person zuordnen",
  "The name applies only to {faces}. From the next run on, similar ones can follow.":
    "Der Name gilt nur für {faces}. Ab dem nächsten Lauf können ähnliche folgen.",

  // people-page.tsx
  "Check faces": "Gesichter prüfen",
  "{photos} with {name}.": "{photos} mit {name}.",
  "This group will not appear any more.": "Diese Gruppe erscheint nicht mehr.",
  "Give a person a name, then you can find their photos. If somebody has this name already, the photos are added.":
    "Gib einer Person einen Namen, dann findest du ihre Bilder. Trägt schon jemand diesen Namen, kommen die Bilder dazu.",
  " {number} smaller groups follow afterwards.": " {number} kleinere Gruppen folgen danach.",
  "The name applies to {photos}. You can correct single mistakes afterwards.":
    "Der Name gilt für {photos}. Einzelne Fehler kannst du danach berichtigen.",
  "Do not ask any more": "Nicht mehr fragen",
  "No people yet. They appear after the next run, as soon as a face is in several photos.":
    "Noch keine Personen. Sie erscheinen nach dem nächsten Lauf, sobald ein Gesicht auf mehreren Bildern ist.",
  "The search for people is switched off.": "Die Suche nach Personen ist ausgeschaltet.",
  Maybe: "Vielleicht",
  Known: "Bekannt",
  "{name} is now called {next}.": "{name} heißt jetzt {next}.",
  "All people": "Alle Personen",
  Rename: "Umbenennen",
  "Rename person": "Person umbenennen",
  "If the name exists already, both become one person.":
    "Gibt es den Namen schon, werden beide zu einer Person.",

  // photographer-dialog.tsx
  "{what} by {name}.": "{what} von {name}.",
  "Own name of {what} removed.": "Eigener Name bei {what} entfernt.",
  "You can also assign a person to a camera permanently, under “Collections”, “Cameras”.":
    "Einer Kamera kannst du auch auf Dauer jemanden zuordnen, unter „Sammlungen“, „Kameras“.",
  "Remove own name": "Eigenen Namen entfernen",

  // place-dialog.tsx
  "{what} with place {name}.{value}": "{what} mit Ort {name}.{value}",
  " It also applies to the surroundings.": " Er gilt auch im Umkreis.",
  "Own place of {what} removed.": "Eigener Ort bei {what} entfernt.",
  "Town or municipality": "Stadt oder Gemeinde",
  "e.g. Hallstatt": "z. B. Hallstatt",
  "No place with this name found.": "Keinen Ort mit diesem Namen gefunden.",
  "Add “{name}”": "„{name}“ neu anlegen",
  "Remove own place": "Eigenen Ort entfernen",
  "near {near}": "bei {near}",
  "New place": "Neuer Ort",
  "Neighboring place or coordinates": "Nachbarort oder Koordinaten",
  "e.g. Hallstatt or 47.56, 13.65": "z. B. Hallstatt oder 47.56, 13.65",
  "These are the coordinates of this item.": "Das sind die Koordinaten dieser Aufnahme.",
  "The place appears there on the map. Coordinates are more precise, map apps usually show them after a long press on the spot.":
    "Dort erscheint der Ort auf der Karte. Koordinaten sind genauer, Karten-Apps zeigen sie meist nach langem Drücken auf die Stelle.",
  "Applies to": "Gilt für",
  "only this selection": "nur diese Auswahl",
  "all within": "alle im Umkreis von",
  "Future items also get this place if their coordinates fit and they are in the same area.":
    "Auch künftige Aufnahmen bekommen diesen Ort, wenn ihre Koordinaten passen und sie im selben Bereich liegen.",

  // review-page.tsx
  Screenshots: "Screenshots",
  "Blurry photos": "Unscharfe Bilder",
  "A decision was not saved.": "Eine Entscheidung wurde nicht gespeichert.",
  "Tap a photo and decide. For now, the trash only hides photos. “Keep” means that a photo does not appear here any more.":
    "Tippe ein Bild an und entscheide. Der Papierkorb blendet Bilder erst einmal nur aus. „Behalten“ heißt, dass ein Bild hier nicht mehr erscheint.",
  "There is nothing to decide here.": "Hier gibt es nichts zu entscheiden.",
  suggestion: "Vorschlag",
  suggestions: "Vorschläge",
  "{text}, {number} older ones follow afterwards": "{text}, {number} ältere folgen danach",
  "{left} left": "Noch {left}",
  "Move to trash": "In den Papierkorb",
  Keep: "Behalten",

  // scrubber.tsx
  "Jump to a month": "Zu einem Monat springen",

  // search-page.tsx
  "Search in this album": "In diesem Album suchen",
  "Search in these photos": "In diesen Bildern suchen",
  "Place, date or event": "Ort, Datum oder Ereignis",
  "Only photos from the map section": "Nur Bilder aus dem Kartenausschnitt",
  Clear: "Aufheben",
  "This album is empty or deleted.": "Dieses Album ist leer oder gelöscht.",
  "Nothing found. Try fewer words or filters.":
    "Nichts gefunden. Versuche es mit weniger Wörtern oder Filtern.",
  "{all}. The latest {count} are shown.": "{all}. Die neuesten {count} sind zu sehen.",
  Tag: "Schlagwort",
  Type: "Art",
  "Photos only": "Bilder",
  "Videos only": "Videos",
  Details: "Angaben",
  "Without place": "Ohne Ort",
  "Place estimated": "Ort geschätzt",
  "Date in conflict": "Datum widersprüchlich",
  Visible: "Zu sehen",
  Places: "Orte",
  Years: "Jahre",
  "The search understands, for example, “August 2027”, “24 December”, “winter”, folder names, tags and people. Words can be combined.":
    "Die Suche versteht zum Beispiel „August 2027“, „24.12.“, „Winter“, Ordnernamen, Schlagwörter und Personen. Wörter lassen sich kombinieren.",

  // selection.tsx
  "marked as favorite": "als Favorit markiert",
  "no favorite any more": "kein Favorit mehr",
  "{count} in the trash.": "{count} im Papierkorb.",
  "{count} removed from the album.": "{count} aus dem Album entfernt.",
  with: "mit",
  without: "ohne",
  "{count} without {name}.": "{count} ohne {name}.",
  "{count} in “{name}”.": "{count} in „{name}“.",
  "Album “{name}” created.": "Album „{name}“ angelegt.",
  Selection: "Auswahl",
  selected: "ausgewählt",
  "Tap photos": "Bilder antippen",
  "Remove from favorites": "Kein Favorit mehr",
  "Mark as favorite": "Als Favorit markieren",
  "Add to album": "In ein Album",
  Share: "Teilen",
  "Change details": "Angaben ändern",
  "Remove from album": "Aus Album",
  "Remove tag": "Schlagwort entfernen",
  "Remove name": "Name entfernen",
  "Remove the name {name}": "Name „{name}“ entfernen",
  "Who may see this": "Wer das sehen darf",
  "{count}. Tap a photo to take it out. The selection stays when you go to other pages.":
    "{count}. Antippen nimmt ein Bild heraus. Die Auswahl bleibt, wenn du zu anderen Seiten gehst.",
  "Take out {photo}": "{photo} herausnehmen",
  "{number} more are not shown.": "{number} weitere sind nicht zu sehen.",
  "Clear selection": "Auswahl aufheben",
  "New album": "Neues Album",
  "Album deleted. The photos stay.": "Album gelöscht. Die Bilder bleiben.",
  "Delete album": "Album löschen",
  "Rename album": "Album umbenennen",
  "An album can only contain photos from one area.":
    "Ein Album kann nur Bilder aus einem Bereich enthalten.",

  // share-dialog.tsx
  "Share {count}": "{count} teilen",
  "At most": "Auf einmal gehen höchstens",
  "items can be shared at once. Please choose fewer.": "Aufnahmen. Bitte wähle weniger aus.",
  "Original files": "Originaldateien",
  "Unchanged and with all details, often also with the exact location.":
    "Unverändert und mit allen Angaben, oft auch mit dem genauen Ort.",
  "Photos rotated as shown here, with date and without location.{value}":
    "Bilder gedreht wie hier, mit Datum und ohne Ort.{value}",
  " Videos may contain their location.": " Videos können ihren Ort enthalten.",
  "Ready, {total}": "Bereit, {total}",
  "{done} of {count} prepared …": "{done} von {count} vorbereitet …",
  "The device cannot share these files.": "Das Gerät kann diese Dateien nicht teilen.",
  Download: "Herunterladen",

  // slide.tsx
  "This photo is not readable.": "Dieses Bild ist nicht lesbar.",
  Play: "Abspielen",
  "The photo cannot be loaded at the moment.": "Das Bild lässt sich gerade nicht laden.",
  "This browser cannot play the video.": "Dieser Browser kann das Video nicht abspielen.",
  "There is no playable version of this video yet. It will be made at night.":
    "Für dieses Video gibt es noch keine abspielbare Fassung. Sie entsteht nachts.",
  "The video cannot be reached at the moment.": "Das Video ist gerade nicht erreichbar.",

  // sorting-page.tsx
  "From an own album": "Aus einem eigenen Album",
  "Folder moves to its year": "Ordner kommt in sein Jahr",
  "By date taken": "Nach Aufnahmedatum",
  "Belongs to another area": "Gehört in einen anderen Bereich",
  "in event folders": "in Ereignisordnern",
  "in other folders with a name": "in anderen Ordnern mit Namen",
  "already in the right month": "schon im richtigen Monat",
  "Sort into folders": "Einsortieren",
  "This is a preview. Only when you confirm it does the next run move the files. Nothing is overwritten or deleted.":
    "Das ist eine Vorschau. Erst wenn du sie bestätigst, verschiebt der nächste Lauf die Dateien. Nichts wird überschrieben oder gelöscht.",
  "Only a preview. Picstead does not move files as long as the configuration does not allow it.":
    "Nur eine Vorschau. Picstead verschiebt keine Dateien, solange die Konfiguration es nicht erlaubt.",
  "{photos} to {total}.": "{photos} in {total}.",
  "photo would move": "Bild käme",
  "photos would move": "Bilder kämen",
  folder: "Ordner",
  folders: "Ordner",
  "Nothing to move.": "Nichts zu verschieben.",
  "These stay:": "Es bleiben:",
  "file would get": "Datei bekäme",
  "files would get": "Dateien bekämen",
  "a number added to the name, because the name exists there already.":
    "eine Nummer an den Namen, weil es ihn dort schon gibt.",
  "Also move {folders} into folders for years": "Auch {folders} in Jahresordner verschieben",
  "whole folder of one trip or event": "ganzen Ordner einer Reise oder eines Ereignisses",
  "whole folders of one trip or event": "ganze Ordner mit je einer Reise oder einem Ereignis",
  "Save a trip or an outing as an album, then its photos get a folder of their own.":
    "Speichere eine Reise oder einen Ausflug als Album, dann bekommen die Bilder einen eigenen Ordner.",
  "Load list of all files": "Liste aller Dateien laden",
  "So far in": "Bisher in",
  "top folder": "oberster Ordner",
  " and {count}": " und {count}",
  "other folder": "weiteren Ordner",
  "other folders": "weiteren Ordnern",
  "Show more": "Mehr anzeigen",
  "Further folders are in the list.": "Weitere Ordner stehen in der Liste.",
  "Also sort folders with a name": "Ordner mit Namen auch einsortieren",
  "Photos in these folders stay where they are because somebody chose the name. Choose a folder to move its photos into folders for months, by date taken. The album with the name of the folder disappears then.":
    "Bilder in diesen Ordnern bleiben, wo sie sind, weil jemand den Namen gewählt hat. Wähle einen Ordner aus, dann kommen seine Bilder nach Aufnahmedatum in die Monatsordner. Das Album mit dem Namen des Ordners verschwindet dann.",
  "Show more folders": "Mehr Ordner anzeigen",
  "Sort {photos} in {area} into folders": "{photos} in {area} einsortieren",
  "Sort {photos} into folders": "{photos} einsortieren",
  "The files are still in the area {area}.": "Die Dateien liegen noch im Bereich {area}.",
  "From {area} to {to}": "Von {area} nach {to}",
  "Move the files of {photos} from {area} to {to}": "{photos}: Dateien aus {area} nach {to} verschieben",
  "Really move files to another area?": "Dateien wirklich in einen anderen Bereich verschieben?",
  "Move files": "Dateien verschieben",
  "These photos already belong to {to} in the app. The next run also moves the files of {photos} there on the storage. In the folders of {area}, they are gone then. Favorites, albums and everything else made by hand are kept.":
    "Diese Fotos gehören in der App schon zu {to}. Der nächste Lauf verschiebt auch die Dateien auf dem Datenspeicher dorthin ({photos}). In den Ordnern von {area} sind sie dann weg. Favoriten, Alben und alles andere von Hand bleibt erhalten.",
  "Slideshow": "Diashow",
  "Slideshow from here": "Diashow ab hier",
  "Order": "Reihenfolge",
  "Oldest first": "Älteste zuerst",
  "Newest first": "Neueste zuerst",
  "Mixed": "Gemischt",
  "Time for each photo": "Zeit je Bild",
  "{seconds} seconds": "{seconds} Sekunden",
  "Play videos with sound": "Videos mit Ton abspielen",
  "Start": "Starten",
  "Continue": "Fortsetzen",
  "Really sort into folders?": "Wirklich einsortieren?",
  "The next run moves {photos} in the area {area} into the folders shown, also on the storage. Favorites, albums and everything else made by hand are kept.":
    "Der nächste Lauf verschiebt {photos} im Bereich {area} in die gezeigten Ordner, auch auf dem Datenspeicher. Favoriten, Alben und alles andere von Hand bleibt erhalten.",
  "Until the run you can withdraw the request, after that you can undo it. A recent backup is still important.":
    "Bis zum Lauf kannst du den Auftrag zurückziehen, danach rückgängig machen. Ein aktuelles Backup ist trotzdem wichtig.",
  "Undo move": "Rückgängig machen",
  "Earlier requests": "Frühere Aufträge",

  // sorting.ts
  "because a file with this name is already at the destination":
    "weil am Ziel schon eine Datei mit diesem Namen liegt",
  "because they are not at the old location any more": "weil sie nicht mehr am alten Ort liegen",
  "because you have withdrawn it": "weil du es zurückgezogen hast",
  "The folder could not be reached.": "Der Ordner war nicht erreichbar.",
  "There is no space left on the storage.": "Auf dem Datenspeicher ist kein Platz mehr.",
  "The configuration does not allow sorting here any more.":
    "Die Konfiguration erlaubt das Einsortieren hier nicht mehr.",
  "The preview has changed in the meantime. Please look at it again.":
    "Die Vorschau hat sich inzwischen geändert. Bitte sieh sie dir noch einmal an.",
  "A request is already waiting for this area.": "Für diesen Bereich wartet schon ein Auftrag.",
  "There is nothing to move.": "Es gibt nichts zu verschieben.",
  "This has already been undone.": "Das wurde schon rückgängig gemacht.",
  "{what} of {date} ({user})": "{what} vom {date} ({user})",
  "{start}: {files} for the next run.": "{start}: {files} auf den nächsten Lauf.",
  "file waits": "Datei wartet",
  "files wait": "Dateien warten",
  "{start}: {moved} moved.": "{start}: {moved} verschoben.",
  "{number} in place {value}.": "{number} liegen, {value}.",
  "file stayed": "Datei blieb",
  "files stayed": "Dateien blieben",

  // stack-page.tsx
  "The cover photo has changed.": "Das Titelbild ist geändert.",
  "Split. This photo and the later ones now stand on their own.":
    "Geteilt. Dieses und die späteren Bilder stehen jetzt für sich.",
  "Single photo": "Einzelnes Bild",
  Stack: "Stapel",
  "This photo does not exist any more.": "Dieses Bild gibt es nicht mehr.",
  "{count} from the same moment. The timeline only shows the cover photo.":
    "{count} aus demselben Moment. Die Zeitachse zeigt nur das Titelbild.",
  "Open a photo to make changes.": "Zum Ändern ein Bild öffnen.",
  "This photo does not belong to a stack.": "Dieses Bild gehört zu keinem Stapel.",
  "The stack is dissolved.": "Der Stapel ist aufgelöst.",
  "Dissolve stack": "Stapel auflösen",

  // tag-dialog.tsx
  "Add tag": "Schlagwort vergeben",
  "e.g. garden": "z. B. Garten",

  // tasks-page.tsx
  "Nothing to decide.": "Nichts zu entscheiden.",
  "The tasks cannot be loaded at the moment.": "Die Aufgaben lassen sich gerade nicht laden.",
  Folders: "Ordner",
  "You see a preview first. Nothing is moved until you confirm it.":
    "Du siehst zuerst eine Vorschau. Erst wenn du sie bestätigst, wird etwas verschoben.",
  "Sort photos into folders": "Bilder einsortieren",
  "Import photos from Google Photos or iCloud.":
    "Bilder aus Google Fotos oder iCloud übernehmen.",
  "View import": "Import ansehen",
  "View {what}": "{what} ansehen",

  // tasks.ts
  "{total} present more than once": "{total} mehrfach vorhanden",
  "{total} in several versions": "{total} in mehreren Fassungen",
  "Duplicate photos": "Doppelte Bilder",
  "Import photos": "Bilder übernehmen",
  "{imports} checked and {value} something new": "{imports} geprüft und {value} Neues",
  "export is": "Export ist",
  "exports are": "Exporte sind",
  contains: "enthält",
  contain: "enthalten",
  "For {dates}, camera, file name or folder do not agree":
    "Bei {dates} passen Kamera, Dateiname oder Ordner nicht zusammen",
  Clarify: "Klären",
  " to sort out": " zum Aussortieren",
  "Look through": "Durchsehen",

  // timeline.tsx
  "Show more photos": "Mehr Bilder zeigen",
  "Show larger photos": "Bilder größer zeigen",
  Select: "Auswählen",
  ", favorite": ", Favorit",
  None: "Keine",
  from: "aus",

  // trash-text.ts
  "because they are not at their location any more": "weil sie nicht mehr an ihrem Ort liegen",
  "because somebody has restored them": "weil jemand sie zurückgeholt hat",
  "because they have not been in the trash long enough":
    "weil sie noch nicht lange genug im Papierkorb liegen",
  "The configuration does not allow deleting here any more.":
    "Die Konfiguration erlaubt das Löschen hier nicht mehr.",
  "The trash has changed in the meantime. Please look at it again.":
    "Der Papierkorb hat sich inzwischen geändert. Bitte sieh ihn dir noch einmal an.",
  "There is nothing to delete.": "Es gibt nichts zu löschen.",
  "Deletion of {date} ({user})": "Löschen vom {date} ({user})",
  "{start}: {count} for the next run.": "{start}: {count} auf den nächsten Lauf.",
  "{start}: {deleted} deleted.": "{start}: {deleted} gelöscht.",
  "For each of them, there is still an identical file in this area.":
    "Von jedem gibt es in diesem Bereich noch eine gleiche Datei.",
  "After that, {value} nowhere in this area any more.":
    "Danach gibt es {value} in diesem Bereich nirgends mehr.",
  "it is": "es",
  "they are": "sie",
  "After that, {last} of them will be nowhere in this area any more.":
    "{last} davon gibt es danach nirgends mehr in diesem Bereich.",

  // trash.tsx
  "{photos} in {area}": "{photos} in {area}",
  "Deleting for good only works once the configuration allows it for an area.":
    "Endgültig löschen geht erst, wenn die Konfiguration es für einen Bereich erlaubt.",
  "Delete {photos} for good": "{photos} endgültig löschen",
  "Not in the trash for {days} days yet, so they cannot be deleted: {photos}.":
    "Noch keine {days} Tage im Papierkorb und daher noch nicht löschbar: {photos}.",
  "Delete for good?": "Endgültig löschen?",
  "The next run deletes {photos} ({size}) in the area {area} from the storage.":
    "Der nächste Lauf löscht {photos} ({size}) im Bereich {area} vom Datenspeicher.",
  "This cannot be undone, only restored from a backup.":
    "Das lässt sich nicht rückgängig machen, nur aus einem Backup zurückholen.",
  "Until the run you can withdraw the request or restore single photos.":
    "Bis zum Lauf kannst du den Auftrag zurückziehen oder einzelne Bilder zurückholen.",
  "Delete for good": "Endgültig löschen",

  // trip-names.ts
  Cruise: "Kreuzfahrt",
  "Round trip": "Rundreise",
  "{start} to {to}": "{start} bis {to}",

  // trips.tsx
  "This trip will not be suggested any more.": "Diese Reise wird nicht mehr vorgeschlagen.",
  "Trips and outings detected": "Reisen und Ausflüge erkannt",
  "Show {trips}": "{trips} zeigen",
  "more trip": "weitere Reise",
  "more trips": "weitere Reisen",
  "{names} and {more} more": "{names} und {more} weitere",
  "Name of the album": "Name des Albums",
  "Save as album": "Als Album speichern",
  "Do not suggest": "Nicht vorschlagen",

  // viewer.tsx
  "The change was not saved.": "Die Änderung wurde nicht gespeichert.",
  "Rotated. The original remains unchanged.": "Gedreht. Das Original bleibt unverändert.",
  "Large view": "Großansicht",
  "probably {name}": "vermutlich {name}",
  "Play live": "Live abspielen",
  "Stack of {count} photos": "Stapel mit {count} Bildern",
  "Cover photo": "Titelbild",
  "Use as cover photo": "Als Titelbild",
  "Split off from here": "Ab hier abtrennen",
  "Rotate right": "Nach rechts drehen",
  Favorite: "Favorit",
  "Previous photo": "Vorheriges Bild",
  "Next photo": "Nächstes Bild",
  "Notifications": "Mitteilungen",
  "The nightly run has problems": "Der nächtliche Lauf hat Probleme",
  "The backup of the photos is too old": "Die Sicherung der Fotos ist zu alt",
  "There are photos of this day from earlier years": "Es gibt Fotos von diesem Tag aus früheren Jahren",
  "This browser does not support notifications. On an iPhone or iPad, add Picstead to the Home Screen first and open it from there.":
    "Dieser Browser kann keine Mitteilungen anzeigen. Lege Picstead auf einem iPhone oder iPad zuerst auf den Home-Bildschirm und öffne es von dort.",
  "They apply to this device only. They pass through the service of the maker of your browser, encrypted and without names, places or photos.":
    "Sie gelten nur für dieses Gerät. Sie laufen über den Dienst des Herstellers deines Browsers, verschlüsselt und ohne Namen, Orte oder Fotos.",
  "A test is on its way. It can take a few minutes.": "Ein Test ist unterwegs. Das kann ein paar Minuten dauern.",
  "Send a test": "Test senden",
  "Switch off on this device": "Auf diesem Gerät ausschalten",
  "Switch on on this device": "Auf diesem Gerät einschalten",
  "Notifications are blocked for this page. You can allow them in the settings of the browser.":
    "Mitteilungen sind für diese Seite gesperrt. Du kannst sie in den Einstellungen des Browsers erlauben.",
  "The browser cannot register for notifications at the moment.": "Der Browser kann sich gerade nicht für Mitteilungen anmelden.",
  "This link is not valid": "Dieser Link ist nicht gültig",
  "It has expired or was withdrawn. Please ask the person who sent it to you.": "Er ist abgelaufen oder wurde zurückgezogen. Bitte frag die Person, die ihn dir geschickt hat.",
  "The photos cannot be loaded": "Die Fotos können nicht geladen werden",
  "Link valid until {date}": "Link gültig bis {date}",
  "Open photo {number}": "Foto {number} öffnen",
  "This album has a password": "Dieses Album hat ein Passwort",
  "Show photos": "Fotos zeigen",
  "Share by link": "Per Link teilen",
  "Share “{name}” by link": "„{name}“ per Link teilen",
  "Everybody with the link sees the photos of this album, without an account. Photos added later appear as well. Videos and places are not shown.": "Jeder mit dem Link sieht die Fotos dieses Albums, ganz ohne Konto. Auch später hinzugefügte Fotos erscheinen. Videos und Orte werden nicht gezeigt.",
  "Valid for": "Gültig für",
  "Password, if you want one": "Passwort, falls gewünscht",
  "Also show dates and descriptions": "Auch Datum und Beschreibung zeigen",
  "The photos are being prepared …": "Die Fotos werden vorbereitet …",
  "Create link": "Link erstellen",
  "This album contains no photos that could be shown.": "Dieses Album enthält keine Fotos, die gezeigt werden könnten.",
  "There is not enough space on the device of Picstead.": "Auf dem Gerät von Picstead ist nicht genug Platz.",
  "Shared albums": "Geteilte Alben",
  "Everybody with one of these links sees the album.": "Jeder mit einem dieser Links sieht das Album.",
  "No album is shared by link. You can do this on the page of an album.": "Kein Album ist per Link geteilt. Das geht auf der Seite eines Albums.",
  "The link no longer works.": "Der Link funktioniert nicht mehr.",
  "Until {date}, created by {user}": "Bis {date}, erstellt von {user}",
  ", with password": ", mit Passwort",
  "Link copied.": "Link kopiert.",
  "Send link": "Link senden",
  "Copy link": "Link kopieren",
} as const;
