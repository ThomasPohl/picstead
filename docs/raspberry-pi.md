# Picstead auf einem Raspberry Pi

Diese Anleitung richtet den Dienst und den nächtlichen Lauf auf einem Raspberry Pi 4 oder neuer ein. Sie passt auch für andere Linux-Geräte mit systemd. Picstead liest die Fotos nur. Dateien verschiebt es erst, wenn man das [eigens erlaubt](#bilder-einsortieren).

> Installation und Dienste sind unter Ubuntu 24.04 mit künstlichen Bildern getestet, auf einem Raspberry Pi und mit einer echten Netzwerkfreigabe noch nicht.

## Voraussetzungen

- Raspberry Pi OS mit **64 Bit**, ab Version „Bookworm“. `getconf LONG_BIT` muss 64 ausgeben.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) und git
- Node.js ab Version 22, nur zum Bauen der Web-App. Ist es auf dem Pi nicht vorhanden, geht es auch [ohne](#ohne-nodejs-auf-dem-pi).
- FFmpeg für Videos: `sudo apt install ffmpeg`. Ohne FFmpeg zeigt die Zeitachse Videos nur als graue Kachel, und alte Formate wie AVI lassen sich nicht abspielen. Es lässt sich jederzeit nachinstallieren.
- Eine SSD für `/var/lib/picstead`. Dort entstehen Datenbank und Vorschaubilder, geschätzt 0,4 MB je Foto, bei HEIC einige MB mehr für die große Fassung. Dazu kommen umgewandelte alte Videos. Für einen Versuch mit wenigen Fotos genügt die SD-Karte.

Die SSD am besten vor der Installation unter `/var/lib/picstead` einbinden, zum Beispiel über `/etc/fstab`.

## 1. Installieren

Als normaler Benutzer, nicht mit `sudo`:

```sh
git clone ADRESSE_DIESES_REPOSITORYS picstead
cd picstead
deploy/install.sh
```

Das Skript baut Picstead ohne besondere Rechte. Danach fragt es mit `sudo` nach dem Passwort und legt Folgendes an:

| Ort | Inhalt |
| --- | --- |
| `/opt/picstead` | Programm und Web-App |
| `/etc/picstead/config.toml` | Konfiguration, zuerst eine Kopie des Beispiels |
| `/var/lib/picstead` | Konten, Änderungsprotokoll, Index und Vorschaubilder |
| `/etc/systemd/system/picstead*` | Dienst, nächtlicher Lauf und Zeitplan |
| `/usr/local/bin/picstead` | Kurzer Befehl für Konten und Läufe |

Es startet noch nichts.

### Ohne Node.js auf dem Pi

Die Web-App auf einem anderen Rechner bauen, den Ordner `web/dist` auf den Pi kopieren und dort `deploy/install.sh --keep-web` aufrufen. Auf beiden Geräten muss derselbe Stand des Repositorys liegen.

## 2. Fotos anbinden

Picstead erwartet die Fotos unter `/mnt/fotos`.

### Netzwerkfreigabe

Auf dem Datenspeicher ein eigenes Konto anlegen, das die Fotos **nur lesen** darf. Auf dem Pi:

```sh
sudo apt install cifs-utils
sudo install -m 0600 /dev/null /etc/picstead/smb-credentials
sudoedit /etc/picstead/smb-credentials
```

Die Datei bekommt zwei Zeilen:

```text
username=KONTO
password=PASSWORT
```

Dann die Vorlage kopieren und in der Zeile `What=` die eigene Freigabe eintragen:

```sh
sudo cp deploy/mnt-fotos.mount /etc/systemd/system/
sudoedit /etc/systemd/system/mnt-fotos.mount
sudo systemctl daemon-reload
```

Dienst und Lauf verbinden die Freigabe beim Start selbst. So lässt sie sich vorher prüfen:

```sh
sudo systemctl start mnt-fotos.mount && sudo ls /mnt/fotos
```

### Platte am Pi

Die Platte über `/etc/fstab` unter `/mnt/fotos` einbinden. Die Gruppe `picstead` muss die Fotos lesen dürfen, denn zu ihr gehören Dienst und Lauf.

## 3. Konfigurieren

```sh
sudoedit /etc/picstead/config.toml
```

Unter `[[areas]]` für jeden Bereich Ordner und Mitglieder eintragen. Die übrigen Werte passen schon zu dieser Installation. Danach die Konten anlegen, mit denselben Namen wie unter `members`:

```sh
picstead user add anna
```

Das erste Konto darf Picstead in der App verwalten. Weitere Personen bekommen das Recht dort oder mit `picstead user admin NAME`.

## 4. Klein anfangen

Für den ersten Versuch als `path` einen einzelnen Ordner mit einigen Hundert Fotos eintragen.

```sh
picstead run
journalctl -u picstead-run
```

Das Protokoll nennt je Bereich die Dauer und unter `read` die Zahl der gelesenen Fotos. Daraus lässt sich hochrechnen, wie lange die ganze Sammlung braucht. Ein Lauf hört nach vier Stunden auf und macht in der nächsten Nacht dort weiter.

Stellt man `path` später auf den übergeordneten Ordner um, ändern sich alle Pfade. Picstead erkennt die Fotos am Inhalt wieder. Fehlen dabei zu viele auf einmal, hält der Lauf an und verlangt `picstead run --accept-missing`.

## 5. Starten

```sh
sudo systemctl enable --now picstead.service picstead-run.timer picstead-run.path
curl http://127.0.0.1:8420/api/health
```

Der Lauf beginnt jede Nacht um 1:30 Uhr. Eine andere Zeit lässt sich mit `sudo systemctl edit picstead-run.timer` festlegen:

```ini
[Timer]
OnCalendar=
OnCalendar=*-*-* 03:00:00
```

## 6. HTTPS mit Caddy

Der Dienst antwortet nur auf dem Pi selbst. Für Handy und PC braucht er einen Proxy mit HTTPS, sonst funktioniert die Anmeldung nicht. [deploy/Caddyfile.example](../deploy/Caddyfile.example) ist eine Vorlage für Caddy. Sie lässt nur Heimnetz und VPN zu.

Wer keine Ports öffnen möchte, holt das Zertifikat über DNS. Dazu braucht Caddy eine [Erweiterung für den eigenen DNS-Anbieter](https://caddyserver.com/docs/automatic-https#dns-challenge). Der Name der App steht mit dem Zertifikat in einem öffentlichen Verzeichnis und sollte deshalb nichts Privates verraten.

## In der App verwalten

Unter „Konto“, „Verwaltung“ lassen sich Benutzer und Speicherorte anlegen, ändern und entfernen. Dort stehen auch der Stand der Indexierung und das Protokoll der Läufe, und „Jetzt einlesen“ startet einen Lauf sofort. Vor Änderungen fragt die App noch einmal nach dem Passwort.

- **Speicherorte** liegen unterhalb der Ordner in `photo_roots`. Entfernt man einen, verschwinden nur seine Bilder aus der App. Die Dateien bleiben, und fügt man den Ordner wieder hinzu, sind auch Favoriten und Alben wieder da.
- **Eine weitere Netzwerkfreigabe** muss zuerst das System verbinden, denn Picstead darf das nicht. Dazu wie in Schritt 2 eine eigene `.mount`-Datei anlegen, zum Beispiel für `/mnt/fotos2`, und diesen Ordner in `photo_roots` ergänzen. Mit `sudo systemctl edit picstead picstead-run` bei beiden unter `[Unit]` `Wants=mnt-fotos2.mount` und `After=mnt-fotos2.mount` eintragen.
- **Private Bereiche bleiben privat.** Wer verwaltet, kann sich nicht selbst zu einem Speicherort anderer Personen hinzufügen. Dateinamen daraus zeigt auch das Protokoll nicht. Wer allerdings auf dem Gerät selbst Administratorrechte hat oder das Passwort einer anderen Person neu setzt, kommt an ihre Bilder.

Ab der ersten Änderung in der App gelten die `[[areas]]` der Konfigurationsdatei nicht mehr. Um zu ihnen zurückzukehren, `/var/lib/picstead/settings/areas.json` löschen.

## Arbeitsspeicher begrenzen

Die Dienstdateien begrenzen den Arbeitsspeicher, damit andere Programme auf dem Pi weiterlaufen. Raspberry Pi OS schaltet diese Funktion des Kernels meist ab. Das zeigt dieser Befehl, in der Ausgabe muss `memory` vorkommen:

```sh
cat /sys/fs/cgroup/cgroup.controllers
```

Fehlt es, in `/boot/firmware/cmdline.txt` am Ende der einzigen Zeile ` cgroup_enable=memory cgroup_memory=1` ergänzen und neu starten. Picstead läuft auch ohne diese Änderung, dann aber ohne Grenze.

## Aktualisieren

```sh
git pull
deploy/install.sh
picstead run
```

Konfiguration, Konten und Index bleiben erhalten. Wer vor der Verwaltung in der App installiert hat, ergänzt aus [config.example.toml](../config.example.toml) die Zeilen `settings`, `photo_roots` und `on_request` und führt einmal aus:

```sh
picstead user admin anna
sudo systemctl enable --now picstead-run.path
```

Eine eigene Kopie von `mnt-fotos.mount` ändert das Skript nicht. Stehen darin noch `file_mode=0400` und `StopWhenUnneeded`, die neue Vorlage übernehmen, sonst lassen sich Videos und Originale nicht öffnen. Nach manchen Updates zeigt die App erst wieder Bilder, wenn ein Lauf fertig ist.

## Handangaben laufend kopieren

Favoriten, eigene Alben, Drehungen und der Papierkorb liegen nur auf dem Pi. Der Dienst kann sie nach jeder Änderung auf den Datenspeicher kopieren, je Tag mit Änderungen eine Datei. Die neuesten 30 bleiben erhalten.

Auf dem Datenspeicher dafür einen **eigenen Ordner außerhalb der Fotos** freigeben und am besten ein eigenes Konto anlegen, das nur dort schreiben darf. Die Zugangsdaten kommen wie bei den Fotos in eine Datei, hier `/etc/picstead/smb-credentials-kopie`. Dann:

```sh
sudo cp deploy/mnt-handangaben.mount /etc/systemd/system/
sudoedit /etc/systemd/system/mnt-handangaben.mount
sudoedit /etc/picstead/config.toml   # log_copy = "/mnt/handangaben" im Abschnitt [storage]
sudo systemctl daemon-reload
sudo systemctl restart picstead
```

In der App steht unter „Konto“, wann die Kopie zuletzt aktuell war. Sie enthält keine Konten und Passwörter, aber Namen und Ordner der Fotos.

Zum Wiederherstellen den Dienst anhalten und die gewünschte Datei angeben:

```sh
sudo systemctl stop picstead
sudo ls /mnt/handangaben
picstead restore /mnt/handangaben/changes-2027-08-14.db
sudo systemctl start picstead
```

Das klappt auch nach einer Neuinstallation, sobald ein Lauf alle Fotos eingelesen hat: Picstead findet die Fotos über Pfad und Inhalt wieder. Der bisherige Stand bleibt als `changes-replaced-….db` im Ordner des Dienstes. Die Konten müssen nach einer Neuinstallation neu angelegt werden.

## Personen und Bildinhalte finden

Beides ist ausgeschaltet, bis man es selbst einschaltet. Bilder und Ergebnisse verlassen den Pi nicht.

- **Personen:** Der Lauf sucht in den Vorschaubildern nach Gesichtern und legt ähnliche zusammen. Namen vergibt man in der App unter „Sammlungen“, „Personen“.
- **Bildinhalte:** Der Lauf erkennt rund 350 Dinge wie „Strand“, „Hund“ oder „Weihnachtsbaum“. Die Suche findet sie wie Orte.

```sh
sudoedit /etc/picstead/config.toml   # enabled = true in [faces], [contents] oder beiden
picstead models                      # lädt einmal die Modelle, 40 MB für Personen, 350 MB für Inhalte
sudo systemctl restart picstead
picstead run
```

Fehlen die Abschnitte noch, sie aus `config.example.toml` übernehmen. Jede Suche dauert höchstens eine Stunde je Lauf, große Sammlungen brauchen mehrere Nächte. Mit `enabled = false` löscht der nächste Lauf alle Merkmale. Die vergebenen Namen bleiben und gelten wieder, wenn man die Suche erneut einschaltet.

## Zählerstände ablesen

Der Lauf erkennt Fotos von Strom- und Gaszählern und liest Stand und Zählernummer. In der App stehen sie unter „Sammlungen“, „Zähler“, mit Verlauf und Verbrauch pro Tag. Falsche Werte lassen sich dort ändern, nicht lesbare eintragen.

```sh
sudoedit /etc/picstead/config.toml   # enabled = true in [contents] und [meters]
picstead models                      # lädt einmal 27 MB zusätzlich
sudo systemctl restart picstead
picstead run
```

Am besten gelingt es gerade von vorn, ohne Spiegelung auf der Anzeige und so nah, dass der Zähler das Bild füllt. Für Zähler mit mehreren Anzeigen braucht jede ein eigenes Foto.

## Aufwendige Schritte auslagern

Ein PC kann Vorschaubilder, Personen, Bildinhalte und Videos viel schneller berechnen als der Pi. Das lohnt sich vor allem beim ersten Einlesen. Der PC liest die Originale nur und legt fertige Ergebnisse in einen Übergabeordner auf dem Datenspeicher. Der nächste Lauf auf dem Pi prüft und übernimmt sie. Ist der PC aus, rechnet der Pi selbst.

**Auf dem Datenspeicher** einen eigenen Ordner außerhalb der Fotos anlegen und zwei Konten: Der PC darf die Fotos lesen und nur in den Übergabeordner schreiben. Das Konto des Pi darf ihn nur lesen. Am besten nur gemeinsame Ordner freigeben, denn im Übergabeordner liegen Vorschaubilder und Merkmale von Gesichtern.

**Auf dem PC** [uv](https://docs.astral.sh/uv/) und für Videos [FFmpeg](https://ffmpeg.org/) installieren, dieses Repository laden und eine Datei `helfer.toml` außerhalb davon anlegen. Hier ein Beispiel für Windows:

```toml
[storage]
library = 'C:\Picstead\index'
service = 'C:\Picstead\konten'

[helper]
folder = '\\nas.example.org\uebergabe'

[faces]
enabled = true
minutes = 600

[contents]
enabled = true
minutes = 600

[[areas]]
id = "gemeinsam"
name = "Gemeinsam"
path = '\\nas.example.org\fotos\gemeinsam'
members = []
```

Im Ordner `backend` einmal die Modelle laden und dann den Helfer starten. Er macht beim nächsten Mal dort weiter, wo er aufgehört hat, und eignet sich deshalb auch für die Aufgabenplanung:

```sh
uv sync --no-default-groups --extra models
uv run --no-sync picstead --config C:\Picstead\helfer.toml models
uv run --no-sync picstead --config C:\Picstead\helfer.toml assist
```

**Auf dem Pi** den Übergabeordner verbinden und in der Konfiguration den Abschnitt `[helper]` einschalten:

```sh
sudo cp deploy/mnt-uebergabe.mount /etc/systemd/system/
sudoedit /etc/systemd/system/mnt-uebergabe.mount
sudoedit /etc/picstead/smb-credentials-uebergabe   # wie in Schritt 2, auch chmod 600
sudoedit /etc/picstead/config.toml
sudo systemctl daemon-reload
```

Mit `only = true` überlässt der Pi Personen, Bildinhalte und die Umwandlung alter Videos ganz dem PC. Auch dann braucht er einmal `picstead models`. Beide Geräte müssen dieselbe Version von Picstead haben. Nach einer Neuinstallation des Pi übergibt `picstead assist --again` alles noch einmal.

## Bilder einsortieren

Unter „Aufgaben“, „Einsortieren“ zeigt die App, welche Bilder in welche Ordner kämen. Wirklich verschieben darf Picstead erst nach drei Schritten, die nur auf dem Gerät selbst möglich sind. **Vorher ein Backup anlegen und das Zurückholen [ausprobieren](#die-rücksicherung-proben).** Am besten mit einem Testordner beginnen, der Kopien enthält.

1. **Schreibrecht für genau einen Ordner.** Auf dem Datenspeicher ein zweites Konto anlegen, das nur im Testordner schreiben darf. Seine Zugangsdaten kommen in eine eigene Datei:

   ```sh
   sudo install -m 0600 /dev/null /etc/picstead/smb-credentials-test
   sudoedit /etc/picstead/smb-credentials-test   # username= und password= wie in Schritt 2
   sudo cp /etc/systemd/system/mnt-fotos.mount /etc/systemd/system/mnt-fotos-test.mount
   sudoedit /etc/systemd/system/mnt-fotos-test.mount
   ```

   In der neuen Datei ändern, alles andere bleibt:

   - `What=` und `Where=` um `/test` ergänzen, zum Beispiel `//nas.example.org/fotos/test` und `/mnt/fotos/test`
   - in `Options=` am Anfang `ro` durch `rw` ersetzen
   - `credentials=/etc/picstead/smb-credentials-test`, `file_mode=0640` und `dir_mode=0750`

   Heißt der Ordner anders, muss auch der Dateiname passen. Den richtigen nennt `systemd-escape -p --suffix=mount /mnt/fotos/test`.

2. **Den Lauf dort schreiben lassen.** Mit `sudo systemctl edit picstead-run` eintragen:

   ```ini
   [Unit]
   Wants=mnt-fotos-test.mount
   After=mnt-fotos-test.mount

   [Service]
   ReadWritePaths=-/mnt/fotos/test
   ```

3. **Den Bereich freigeben.** In der Konfiguration die Kennung (`id`) des Bereichs nennen. Wurde er in der App angelegt, zeigt sie `sudo grep '"id"' /var/lib/picstead/settings/areas.json`.

   ```toml
   [sorting]
   areas = ["test"]
   ```

   ```sh
   sudo systemctl daemon-reload
   sudo systemctl restart picstead
   ```

Danach lässt sich die Vorschau bestätigen, auch nur für einzelne Ordner. Der nächste Lauf verschiebt die Dateien, sofort geht es mit `picstead run`. Bis dahin lässt sich der Auftrag zurückziehen, danach rückgängig machen.

- **Nichts wird überschrieben oder gelöscht.** Ist ein Name am Ziel vergeben oder hat sich die Datei geändert, bleibt sie liegen, und die App nennt den Grund.
- **Ordner mit Namen** wie „Scans Oma“ bleiben zuerst, wie sie sind. Sollen ihre Bilder auch in die Monatsordner, in der Vorschau „Ordner mit Namen auch einsortieren“ öffnen und die Ordner auswählen.
- **Alte Ordner bleiben stehen**, auch wenn sie leer sind.
- **Andere Programme** merken vom Verschieben nichts. Sichert ein Handy seine Bilder in denselben Ordner, lädt es sie danach vielleicht noch einmal hoch. Das zuerst mit wenigen Bildern ausprobieren.
- **Wieder abschalten:** den Abschnitt `[sorting]` entfernen und den Dienst neu starten.

## Papierkorb leeren

Der Papierkorb der App blendet Bilder nur aus. Endgültig löschen lässt sich ein Bild erst, wenn es 30 Tage darin liegt und die Konfiguration das für seinen Bereich erlaubt. **Zurück kommt eine gelöschte Datei nur aus dem Backup.**

1. Der Lauf braucht das Schreibrecht wie beim [Einsortieren](#bilder-einsortieren), Schritte 1 und 2. Wer das schon eingerichtet hat, überspringt das.
2. In der Konfiguration den Bereich nennen und danach `sudo systemctl restart picstead` ausführen:

   ```toml
   [trash]
   areas = ["test"]
   ```

   Die Erlaubnis zum Einsortieren reicht nicht, und umgekehrt auch nicht.

3. In der App unter „Aufgaben“, „Papierkorb“ das Löschen bestätigen. Der nächste Lauf löscht die Dateien, sofort geht es mit `picstead run`.

- **Bis zum Lauf** lässt sich der Auftrag zurückziehen. Wer ein einzelnes Bild zurückholt, nimmt es damit aus dem Auftrag.
- **Im Zweifel bleibt eine Datei liegen.** Der Lauf liest jede Datei vorher ganz und löscht sie nur, wenn sie noch genau die bestätigte ist.
- **Ordner bleiben stehen**, auch wenn sie leer sind.
- **Kommt eine gelöschte Datei wieder**, etwa aus dem Backup oder weil ein Handy sie noch einmal sichert, liegt sie in der App wieder im Papierkorb. Gelöscht wird sie erst, wenn jemand sie zurückholt, noch einmal in den Papierkorb legt und 30 Tage später das Löschen bestätigt.
- **Ein eigener Papierkorb des Datenspeichers** behält die Dateien womöglich weiter. Platz wird dann erst frei, wenn auch er geleert ist.

## Bilder aus Google Fotos und iCloud übernehmen

Der Lauf vergleicht einen Export mit dem Bestand, und die App zeigt, was neu, doppelt oder schon gelöscht ist. Erst nach einer Bestätigung kopiert der nächste Lauf, was fehlt. Der Export ändert sich nie, und vorhandene Dateien bleiben, wie sie sind.

1. **Den Export holen.** Bei Google mit [Takeout](https://takeout.google.com) nur „Google Fotos“ wählen, bei Apple unter [privacy.apple.com](https://privacy.apple.com) eine Kopie der Fotos anfordern.
2. **Ablegen.** Alle Archive eines Exports in denselben Ordner entpacken, und zwar so:

   ```text
   /mnt/import/           der Ordner aus der Konfiguration
     test/                die Kennung (id) des Bereichs, in den die Bilder sollen
       google-2027/       ein Export, der Name ist frei
         Takeout/…
   ```

   Der Ordner braucht so viel Platz wie der Export und darf in keinem Bereich liegen. Für den Benutzer `picstead-run` muss er lesbar sein, mehr nicht. Die JSON-Dateien von Google gehören dazu, sie enthalten Datum und Ort.

3. **Schreiben lassen.** Der Lauf braucht im Bereich das Schreibrecht wie beim [Einsortieren](#bilder-einsortieren), Schritte 1 und 2.
4. **Freigeben** und danach `sudo systemctl restart picstead` ausführen:

   ```toml
   [import]
   folder = "/mnt/import"
   areas = ["test"]
   ```

5. Der nächste Lauf prüft den Export. Das dauert je Bild etwa so lange wie das Einlesen, bei vielen Bildern also mehrere Nächte. Danach steht das Ergebnis in der App unter „Aufgaben“, „Import“ zum Bestätigen.

- **Ziel** ist der Ordner `Import/<Name des Exports>` im Bereich. Alben behalten darin ihren Ordner. Alles andere lässt sich danach [einsortieren](#bilder-einsortieren).
- **Nicht übernommen** werden gleiche Dateien, gleich große oder kleinere Fassungen vorhandener Bilder und alles, was in der App gelöscht ist oder im Papierkorb liegt. Ist die Fassung im Export größer, kommt sie dazu, und unter „Doppelte Bilder“ entscheidet jemand, welche bleibt.
- **Andere Formate** wie TIFF kennt Picstead nicht. Sie bleiben im Export, und die App nennt ihre Zahl.
- **Rückgängig machen** geht über den Papierkorb. Das Album mit dem Namen des Exports oder die einzelnen Alben zeigen, was dazukam.
- **Abbrechen** geht jederzeit. Was schon kopiert ist, bleibt. Ein unterbrochener Import geht beim nächsten Lauf weiter.
- **Datum und Ort aus Google Fotos** zählen nur, wenn das Bild selbst, sein Name und das Video nichts sagen. Das gilt auch für Bilder, die schon da waren.
- **Den Export aufheben**, bis alles geprüft ist. Geht der Index verloren, liest der Lauf Datum und Ort von Google nur aus dem Export wieder ein.
- **Nicht übernommen** werden bisher Beschreibungen, Personen und die Zuordnung zu Alben, wenn das Bild schon da war.

## Vorab prüfen, was ein Import brächte

Wer seine Bilder aus Google Fotos oder iCloud exportiert hat, kann den entpackten Ordner mit dem Bestand vergleichen. Der Befehl liest nur und übernimmt nichts:

```sh
picstead compare /mnt/export/takeout
picstead compare /mnt/export/takeout --csv > vergleich.csv   # Tabelle mit jeder Datei
```

| Ergebnis | Bedeutung |
| --- | --- |
| `known` | Genau diese Datei ist schon da |
| `version` | Das Bild ist schon da, gleich groß oder größer |
| `better` | Das Bild ist da, aber kleiner als im Ordner |
| `repeated` | Mehrfach im Ordner, bei Google etwa durch Alben |
| `new` | Fehlt im Bestand |
| `unreadable` | Lässt sich nicht öffnen |

Der Ordner muss für den Benutzer `picstead-run` lesbar sein und darf nicht in einem Bereich liegen. Der Vergleich dauert je unbekanntem Bild etwa so lange wie das Einlesen, am besten beginnt man mit einem Monat. Verglichen wird mit allen Bereichen, auch privaten, deshalb gehört die Tabelle nicht in fremde Hände. Zugeschnittene oder stark bearbeitete Bilder gelten als neu, ebenso umgewandelte Videos.

## KI-Programme anbinden (MCP)

Programme wie Claude können damit Bilder suchen und Angaben wie Datum, Ort, Album und Schlagwörter lesen. Ändern können sie nichts. Bilder, Koordinaten, Dateinamen und Namen von Personen gibt die Schnittstelle nicht heraus. Was sie liefert, geht an den Anbieter des Programms.

1. In `/etc/picstead/config.toml` im Abschnitt `[mcp]` `enabled = true` und die Adresse der App eintragen, dann `sudo systemctl restart picstead`.
2. In der App unter „Konto“, „KI-Zugang“ einen Zugang anlegen. Jede Person wählt selbst, welche ihrer Bereiche er lesen darf, und kann ihn jederzeit widerrufen. Dort stehen auch die letzten Abfragen.

**Claude Code:** Den angezeigten Befehl am Rechner ausführen.

**Claude Desktop:** Es startet für Adressen im Heimnetz ein kleines Hilfsprogramm. Dazu Python ab 3.9 installieren, [clients/picstead_mcp.py](../clients/picstead_mcp.py) auf den Rechner kopieren und in `claude_desktop_config.json` eintragen:

```json
{
  "mcpServers": {
    "picstead": {
      "command": "python",
      "args": ["C:\\Picstead\\picstead_mcp.py"],
      "env": {
        "PICSTEAD_MCP": "https://fotos.example.org/mcp",
        "PICSTEAD_TOKEN": "picstead_…"
      }
    }
  }
}
```

**Nur im Heimnetz:** Der Dienst lehnt Anfragen ab, deren Adresse nicht aus einem privaten Netz stammt. Ein VPN in den eigenen Router gehört meist dazu. Mit `networks` lässt sich das enger fassen. In der Claude-App auf dem Handy und auf claude.ai geht der Zugang nicht, denn sie verbinden sich aus dem Internet. Steht vor Caddy noch ein Tunnel oder ein weiterer Proxy, sieht der Dienst nur dessen Adresse. Dann `/mcp` dort sperren.

## Sichern

Vorschaubilder lassen sich neu erzeugen. Konten, Konfiguration, Bildnummern und alles von Hand Eingegebene, zum Beispiel Favoriten, dagegen nicht.

```sh
sudo systemctl stop picstead
sudo sh -c 'umask 077; tar -czf /root/picstead-sicherung.tar.gz -C / \
  etc/picstead var/lib/picstead/service var/lib/picstead/settings var/lib/picstead/library/published'
sudo systemctl start picstead
```

Die Datei enthält auch das Passwort der Freigabe. Sie gehört an einen geschützten Ort auf einem anderen Gerät.

Zum Wiederherstellen Picstead installieren, die Sicherung entpacken und den neuesten Stand als Hauptdatenbank einsetzen:

```sh
sudo systemctl stop picstead
sudo tar -xzf /root/picstead-sicherung.tar.gz -C /
sudo sh -c 'cd /var/lib/picstead/library &&
  cp "$(ls published/library-*.db | tail -n 1)" library.db &&
  chown -R picstead-run:picstead . &&
  chown -R picstead-service:picstead ../service ../settings'
picstead run
sudo systemctl start picstead
```

### An das Backup der Fotos erinnern

Die Fotos selbst sichert ein anderes Programm, am besten auf eine externe Platte. Picstead kann warnen, wenn das ausbleibt. Dafür muss dieses Programm nach jedem Erfolg eine Datei ändern, die der Dienst sehen kann, zum Beispiel in einem Skript:

```sh
rsync -a /volume1/photo/ /volumeUSB1/photo/ && touch /volume1/handangaben/backup-ok
```

In der Konfiguration:

```toml
[backup]
file = "/mnt/handangaben/backup-ok"
days = 8
```

Ist die Datei älter als acht Tage, erscheint in der App ein Hinweis. Ob sich das Backup wirklich zurückspielen lässt, zeigt nur ein Versuch.

### Die Rücksicherung proben

1. Mit dem Backup-Programm einen Ordner an einen **anderen** Ort zurückholen, zum Beispiel ein Jahr nach `/mnt/probe`. Nicht über die vorhandenen Bilder. Am besten einen Ordner, der sich seit dem Backup nicht geändert hat, und den ganzen Ordner.
2. Auf dem Pi vergleichen. Der Befehl liest nur den zurückgeholten Ordner und vergleicht Prüfsummen mit dem Index:

   ```sh
   picstead check-backup /mnt/probe
   ```

3. Das Ergebnis steht danach auch in der App unter „Verwaltung“. Den Ordner wieder löschen.

Der Ordner muss für den Benutzer `picstead-run` lesbar sein. Wie tief er liegt, ist egal, Picstead findet die passende Stelle im Bestand selbst und nennt sie.

**Bestanden** ist die Probe nur, wenn der Ordner vollständig ist und jede Datei mit dem Bestand übereinstimmt. Sonst:

- **Andere Inhalte** bei gleichem Namen heißen: Das Backup ist beschädigt, oder jemand hat das Bild seit dem Backup geändert. Beide Dateien ansehen.
- **Fehlende Dateien** kamen nach dem Backup dazu, oder der Ordner wurde nur zum Teil zurückgeholt. Im zweiten Fall das Zurückholen wiederholen.
- **Unbekannte Dateien** liegen nicht mehr im Bestand, oder der Lauf hat sie noch nicht eingelesen. Dann zuerst `picstead run` starten.

Der Befehl zeigt jeweils die ersten zehn Namen, mit `--all` alle.

Den Ordner nicht über einen zweiten Weg auf die Originale zeigen lassen, etwa eine weitere Freigabe. Dann vergliche Picstead die Originale mit sich selbst.

## Wenn etwas nicht klappt

| Anzeichen | Nächster Schritt |
| --- | --- |
| Der Lauf startet nicht | `systemctl status picstead-run mnt-fotos.mount`. Meist ist die Freigabe nicht erreichbar. |
| Beim Einsortieren heißt es, der Lauf darf nicht schreiben | `systemctl status mnt-fotos-test.mount` und [Schritt 1 und 2](#bilder-einsortieren) prüfen. Der Auftrag bleibt bestehen und folgt beim nächsten Lauf. |
| Der Lauf meldet einen Fehler | `journalctl -u picstead-run -n 50` |
| Viele Fotos fehlen auf einmal | Prüfen, ob der Ordner vollständig verbunden ist. Wurden sie wirklich entfernt: `picstead run --accept-missing` |
| Videos laufen nicht, Fotos bleiben beim Zoomen unscharf | `sudo systemctl start mnt-fotos.mount`. Danach mit `sudo -u picstead-service ls /mnt/fotos` prüfen, ob der Dienst lesen darf. |
| Ein altes Video hat noch keine abspielbare Fassung | Umgewandelt wird am Ende des Laufs. `journalctl -u picstead-run` nennt den Stand. |
| Unter „Konto“ steht, dass die Kopie nicht klappt | `sudo systemctl start mnt-handangaben.mount`. Danach versucht es der Dienst innerhalb von zehn Minuten wieder. |
| Die App ist nicht erreichbar | `systemctl status picstead` und `journalctl -u picstead -n 50` |
| Die Anmeldung klappt, danach erscheint sie wieder | Die Seite wurde ohne HTTPS geöffnet. |

## Was die Dienste dürfen

| | Dienst | Nächtlicher Lauf |
| --- | --- | --- |
| Benutzer | `picstead-service` | `picstead-run` |
| Fotos | nur lesen | nur lesen |
| Kopie der Handangaben | lesen und schreiben | nur lesen, wenn die Rechte es erlauben |
| Index und Vorschaubilder | nur lesen | lesen und schreiben |
| Konten, Anmeldungen und Änderungsprotokoll | lesen und schreiben | kein Zugriff |
| Ergebnisse eines anderen Rechners | nicht nötig | nur lesen |
| Speicherorte aus der App | lesen und schreiben | nur lesen |
| Passwort der Freigabe | kein Zugriff | kein Zugriff |
| Netz | nur auf dem Pi selbst | keines |

Bildprogramme und FFmpeg laufen im nächtlichen Lauf und haben damit ebenfalls kein Netz. Die Freigabe verbindet das System, nicht der Lauf.

## Entfernen

```sh
sudo systemctl disable --now picstead.service picstead-run.timer picstead-run.path
sudo rm -r /opt/picstead /usr/local/bin/picstead /etc/systemd/system/picstead*
sudo systemctl daemon-reload
```

Konfiguration und Daten bleiben in `/etc/picstead` und `/var/lib/picstead`, bis man sie selbst löscht.
