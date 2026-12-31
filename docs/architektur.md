# Architektur

```text
Originale ──nur lesen──▶ nächtlicher Lauf ──▶ Hauptdatenbank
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
| `web` | Web-App |

## Regeln, auf die sich der Code verlässt

- **Jede Datenbank hat genau einen Schreiber.** Der Lauf schreibt die Hauptdatenbank, der Dienst Konten und Anmeldungen. Beide können deshalb unter getrennten Benutzern laufen.
- **Ein neuer Stand gilt ganz oder gar nicht.** Der Lauf legt eine vollständige Kopie ab und tauscht danach nur einen Verweis aus.
- **Jedes Bild hat eine feste, zufällige Nummer.** Sie bleibt beim Verschieben und Umbenennen erhalten. Exakte Duplikate haben denselben Fingerabdruck, aber verschiedene Nummern.
- **Jede Angabe behält ihre Quelle.** Für die Aufnahmezeit gilt zuerst EXIF, dann Dateiname, Ordnername und Dateidatum. Abweichende Werte bleiben in der Tabelle `claim` erhalten.
- **Bereiche sind getrennt.** Der Dienst gibt nur Bereiche heraus, in denen das Konto Mitglied ist. Ordner von Bereichen dürfen nicht ineinander liegen, und Verknüpfungen werden nicht verfolgt.
- **Bilder sind fremde Eingaben.** Sie werden in einem eigenen Prozess geöffnet. Stürzt er ab oder hängt er, wird nur dieses Bild als nicht lesbar vermerkt.
- **Fehlen plötzlich viele Bilder, hält der Lauf für diesen Bereich an.** Das schützt vor einem nicht verbundenen Ordner. Wer die Bilder wirklich entfernt hat, startet einmal mit `--accept-missing`.

## Was noch fehlt

- Vorschaubilder, Index-Dateien je Jahr, Zeitachse, Großansicht und Suche
- Ortsnamen zu GPS-Angaben
- Änderungsprotokoll für alles, was von Hand eingegeben wird. Bildnummern stehen bisher nur in der Hauptdatenbank. Das Protokoll muss deshalb zu jeder Nummer auch Fingerabdruck und Pfad festhalten, damit sich die Zuordnung wiederherstellen lässt.
- Zusammengehörige Dateien wie Bild und Video eines Live Photos erkennen
- Anleitung und Dienstdateien für den Raspberry Pi. Dort sollen Lauf und Dienst eigene Benutzer bekommen, und der Bildprozess läuft ohne Netzzugang.
