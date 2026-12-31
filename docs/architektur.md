# Architektur

```text
Originale ──nur lesen──▶ nächtlicher Lauf ──▶ Hauptdatenbank, Vorschaubilder
                                                   │ vollständige Kopie
                                                   ▼
Web-App ◀──HTTPS-Proxy──▶ Dienst ◀──nur lesen── veröffentlichter Stand
                             │
                             ▼
                    Konten und Anmeldungen
```

| Ordner | Inhalt |
| --- | --- |
| `backend/src/picstead/nightly` | Nächtlicher Lauf |
| `backend/src/picstead/service` | Dienst mit Anmeldung |
| `backend/src/picstead/library.py` | Hauptdatenbank und veröffentlichter Stand |
| `backend/src/picstead/testdata.py` | Erzeugt den Testordner |
| `backend/src/picstead/previews.py` | Ablage der Vorschaubilder |
| `web` | Web-App |

## Regeln, auf die sich der Code verlässt

- **Jede Datenbank hat genau einen Schreiber.** Der Lauf schreibt die Hauptdatenbank, der Dienst Konten und Anmeldungen. Beide können deshalb unter getrennten Benutzern laufen.
- **Ein neuer Stand gilt ganz oder gar nicht.** Der Lauf legt eine vollständige Kopie ab und tauscht danach nur einen Verweis aus.
- **Jedes Bild hat eine feste, zufällige Nummer.** Sie bleibt beim Verschieben und Umbenennen erhalten. Exakte Duplikate haben denselben Fingerabdruck, aber verschiedene Nummern.
- **Jede Angabe behält ihre Quelle.** Für die Aufnahmezeit gilt zuerst EXIF, dann Dateiname, Ordnername und Dateidatum. Abweichende Werte bleiben in der Tabelle `claim` erhalten.
- **Bereiche sind getrennt.** Der Dienst gibt nur Bereiche heraus, in denen das Konto Mitglied ist. Ordner von Bereichen dürfen nicht ineinander liegen, und Verknüpfungen werden nicht verfolgt.
- **Bilder sind fremde Eingaben.** Sie werden in einem eigenen Prozess geöffnet. Stürzt er ab oder hängt er, wird nur dieses Bild als nicht lesbar vermerkt.
- **Fehlen plötzlich viele Bilder, hält der Lauf für diesen Bereich an.** Das schützt vor einem nicht verbundenen Ordner. Wer die Bilder wirklich entfernt hat, startet einmal mit `--accept-missing`.

## Vorschaubilder

Der Lauf erzeugt je Bild zwei JPEG-Dateien und eine Durchschnittsfarbe. Er liest jedes Original dafür nur einmal.

| Stufe | Größe | Wofür |
| --- | --- | --- |
| Farbe | 6 Zeichen im Index | Sofort sichtbar, bis die Kachel da ist |
| Kachel | 320 × 320 Pixel | Zeitachse |
| Vorschau | höchstens 2016 Pixel | Großansicht |

- Die Dateien heißen nach dem Fingerabdruck des Originals. Verschobene Bilder werden deshalb nicht neu berechnet, und exakte Duplikate teilen sich die Vorschau.
- Vorschaubilder enthalten keine Metadaten, also auch keinen Ort. Farben sind nach sRGB umgerechnet.
- Nach einem vollständigen Lauf verschwinden die Vorschaubilder gelöschter Originale.

## Zeitachse

1. `/api/overview` nennt die Anzahl der Bilder je Monat. Damit steht die Höhe der ganzen Zeitachse sofort fest.
2. `/api/years/{jahr}` liefert Nummer, Zeit, Farbe und Maße der Bilder eines Jahres.
3. `/api/packs/{monat}/{nummer}/{version}` liefert bis zu 100 Kacheln auf einmal.

Der Dienst stellt die Pakete beim Abruf zusammen. Die Version ergibt sich aus dem Inhalt: Der Browser darf ein Paket dauerhaft behalten, und nach einem Lauf lädt er nur geänderte Monate neu. Passt die Version nicht mehr, antwortet der Dienst mit 409, und die App holt den neuen Stand.

Die App zeichnet nur die sichtbaren Bilder und bricht Abrufe ab, die nach einem Sprung nicht mehr gebraucht werden.

## Großansicht

`/api/photos/{nummer}/preview` liefert die große Vorschau. Der Browser fragt jedes Mal nach, ob sie noch gilt, und lädt sie nur bei einer Änderung neu.

`gestures.ts` deutet Finger, Maus und Trackpad, `zoom.ts` rechnet. Beide kennen die Oberfläche nicht und lassen sich ohne Browser testen. Im Dokument liegen immer nur das gezeigte Bild und seine Nachbarn.

## Was noch fehlt

- Suche
- Originale für starkes Zoomen. Bisher vergrößert die Großansicht nur die Vorschau.
- Standbilder für Videos. Videos und nicht lesbare Bilder erscheinen als graue Kachel mit Symbol.
- Ortsnamen zu GPS-Angaben
- Änderungsprotokoll für alles, was von Hand eingegeben wird. Bildnummern stehen bisher nur in der Hauptdatenbank. Das Protokoll muss deshalb zu jeder Nummer auch Fingerabdruck und Pfad festhalten, damit sich die Zuordnung wiederherstellen lässt.
- Zusammengehörige Dateien wie Bild und Video eines Live Photos erkennen
- Anleitung und Dienstdateien für den Raspberry Pi. Dort sollen Lauf und Dienst eigene Benutzer bekommen, und der Bildprozess läuft ohne Netzzugang.
