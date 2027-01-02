# Picstead

Picstead zeigt die eigene Fotosammlung im Browser und auf dem Handy, ohne sie aus der Hand zu geben. Die Originale bleiben auf dem eigenen Datenspeicher. Ein nächtlicher Lauf liest sie ein, ein kleiner Dienst liefert die Web-App aus. Beides ist für sparsame Geräte wie einen Raspberry Pi gedacht und läuft auch unter Windows.

**Stand:** Früher Prototyp. Anmeldung, nächtlicher Lauf, Zeitachse, Großansicht, Videos, Live Photos, die Suche nach Datum, Ort und Ordnername, Filter, Favoriten, Schlagwörter, die Suche nach Personen und Bildinhalten, die Zuordnung von Kameras zu Personen, Drehen, Alben aus Ordnernamen und von Hand, das Festlegen von Aufnahmedatum und Ort, das Klären widersprüchlicher Datumsangaben, eigene Beschreibungen, das Ansehen des letzten Stands ohne Verbindung, das Teilen und Herunterladen, eine Weltkarte, das Zuordnen einzelner Bilder zu einem privaten Bereich, das Einsortieren in Ordner nach Jahr und Ereignis, Stapel ähnlicher Bilder, Albumvorschläge für erkannte Reisen, Rückblicke auf frühere Jahre, täglich wechselnde Collagen, das Ablesen von Strom- und Gaszählern, das Ausblenden exakter Duplikate und kleinerer Fassungen und Vorschläge zum Aussortieren von Screenshots und unscharfen Bildern funktionieren. Benutzer, Speicherorte und Läufe lassen sich in der App verwalten. Wer möchte, gibt KI-Programmen im Heimnetz lesenden Zugang über [MCP](docs/raspberry-pi.md#ki-programme-anbinden-mcp). Picstead liest die Originale nur. Dateien in andere Ordner verschiebt es erst, wenn man das [in der Konfiguration erlaubt](docs/raspberry-pi.md#bilder-einsortieren) und in der App bestätigt. Endgültig löschen lässt sich ein Bild genauso nur mit [eigener Erlaubnis](docs/raspberry-pi.md#papierkorb-leeren) und frühestens nach 30 Tagen im Papierkorb. Fehlende Bilder aus Google Fotos oder iCloud kopiert Picstead auf Wunsch aus einem [Export](docs/raspberry-pi.md#bilder-aus-google-fotos-und-icloud-übernehmen) dazu.

## Ausprobieren

Gebraucht werden [uv](https://docs.astral.sh/uv/) und Node.js ab Version 22. Der Testordner enthält nur künstliche Bilder. Für Videos zusätzlich [FFmpeg](https://ffmpeg.org/) installieren, es ist nicht Teil von Picstead.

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

Danach läuft die App unter <http://127.0.0.1:8420>. `anna` sieht beide Bereiche des Testordners, `ben` nur den gemeinsamen.

Die Suche nach Personen braucht zusätzlich `uv sync --extra models`, `enabled = true` im Abschnitt `[faces]` der Konfiguration und einmal `picstead models`. Für die Suche nach Bildinhalten gilt dasselbe mit dem Abschnitt `[contents]`, für das Ablesen von Zählern zusätzlich mit `[meters]`.

Für Tempomessungen lassen sich mehr und größere Bilder erzeugen, zum Beispiel mit `--count 1000 --size 4032`.

## Einrichten

Für einen Raspberry Pi und andere Linux-Geräte gibt es eine [Schritt-für-Schritt-Anleitung](docs/raspberry-pi.md) mit Installationsskript und Dienstdateien. Von Hand geht es so:

[config.example.toml](config.example.toml) kopieren, anpassen und außerhalb des Repositorys ablegen. Domain, Pfade, Konten und Zugangsdaten gehören nie ins Repository.

Der Dienst ist nur auf dem eigenen Gerät erreichbar. Für andere Geräte im Heimnetz braucht er einen Proxy mit HTTPS davor, zum Beispiel [Caddy](https://caddyserver.com/).

| Befehl | Zweck |
| --- | --- |
| `picstead run` | Alle Bereiche einmal einlesen. Mit `--max-minutes 120` hört der Lauf rechtzeitig auf und macht beim nächsten Mal weiter. |
| `picstead serve` | Den Dienst starten |
| `picstead assist` | Auf einem schnelleren Rechner die aufwendigen Schritte vorab erledigen, siehe [Anleitung](docs/raspberry-pi.md#aufwendige-schritte-auslagern) |
| `picstead models` | Die Modelle für die Suche nach Personen und Bildinhalten und für Zählerstände laden, siehe [Anleitung](docs/raspberry-pi.md#personen-und-bildinhalte-finden) |
| `picstead user add NAME` | Konto anlegen, ebenso `list`, `password`, `remove` und `admin`, das die Verwaltung in der App erlaubt |
| `picstead check-backup ORDNER` | Prüfen, ob aus dem Backup zurückgeholte Dateien mit dem Bestand übereinstimmen, siehe [Anleitung](docs/raspberry-pi.md#die-rücksicherung-proben) |
| `picstead compare ORDNER` | Zeigen, was ein Import dieses Ordners brächte, ohne etwas zu ändern, siehe [Anleitung](docs/raspberry-pi.md#vorab-prüfen-was-ein-import-brächte) |
| `picstead testdata ORDNER` | Künstliche Testbilder erzeugen |

Nach einem Update zeigt die App erst wieder Bilder, wenn `picstead run` einmal gelaufen ist.

## Entwickeln

```sh
cd backend
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -n auto

cd ../web
npm run build && npm test
```

Für die Arbeit an der Oberfläche startet `npm run dev` einen Entwicklungsserver, der Anfragen an den laufenden Dienst weiterreicht.

Echte Fotos, private Ordnernamen und Adressen gehören weder in Tests noch in Commits. Wie die Teile zusammenspielen, steht in [docs/architektur.md](docs/architektur.md).

## Lizenz

[Apache License 2.0](LICENSE). Die Lizenzen der verwendeten Bibliotheken stehen in [docs/lizenzen.md](docs/lizenzen.md).
