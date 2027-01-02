# Architektur

```text
Originale ──nur lesen*─▶ nächtlicher Lauf ──▶ Hauptdatenbank, Vorschaubilder
    └──────nur lesen──▶ Dienst, für Videos und starkes Zoomen
                                                   │ vollständige Kopie
                                                   ▼
Web-App ◀──HTTPS-Proxy──▶ Dienst ◀──nur lesen── veröffentlichter Stand
                             │
                             ▼
                    Konten und Anmeldungen
```

\* Nur in freigegebenen Bereichen verschiebt der Lauf Dateien, siehe [Einsortieren](#einsortieren).

| Ordner | Inhalt |
| --- | --- |
| `backend/src/picstead/nightly` | Nächtlicher Lauf |
| `backend/src/picstead/service` | Dienst mit Anmeldung |
| `backend/src/picstead/library.py` | Hauptdatenbank und veröffentlichter Stand |
| `backend/src/picstead/testdata.py` | Erzeugt den Testordner |
| `backend/src/picstead/previews.py` | Ablage der Vorschaubilder |
| `web` | Web-App |
| `deploy` | Installation und Dienstdateien für Linux, siehe [raspberry-pi.md](raspberry-pi.md) |

## Regeln, auf die sich der Code verlässt

- **Jede Datenbank hat genau einen Schreiber.** Der Lauf schreibt die Hauptdatenbank, der Dienst Konten, Anmeldungen und Änderungen von Hand. Beide können deshalb unter getrennten Benutzern laufen.
- **Ein neuer Stand gilt ganz oder gar nicht.** Der Lauf legt eine vollständige Kopie ab und tauscht danach nur einen Verweis aus. Einen Stand aus einer anderen Version von Picstead ignoriert der Dienst bis zum nächsten Lauf.
- **Jedes Bild hat eine feste, zufällige Nummer.** Sie bleibt beim Verschieben und Umbenennen erhalten. Exakte Duplikate haben denselben Fingerabdruck, aber verschiedene Nummern.
- **Jede Angabe behält ihre Quelle.** Für die Aufnahmezeit gilt zuerst EXIF oder die Ortszeit im Video, dann Dateiname (siehe `nightly/dates.py`), allgemeine Zeitangabe der Videodatei und Ordnername. Das Dateidatum zählt nicht, denn es ist oft nur der Tag des Kopierens. Ohne andere Angabe hat ein Bild kein Datum und steht am Ende der Zeitachse unter „Ohne Datum“. Abweichende Werte bleiben in der Tabelle `claim` erhalten.
- **Bereiche sind getrennt.** Der Dienst gibt nur Bereiche heraus, in denen das Konto Mitglied ist. Ordner von Bereichen dürfen nicht ineinander liegen, und Verknüpfungen werden nicht verfolgt.
- **Bilder sind fremde Eingaben.** Sie werden in einem eigenen Prozess geöffnet. Stürzt er ab oder hängt er, wird nur dieses Bild als nicht lesbar vermerkt.
- **Fehlen plötzlich viele Bilder, hält der Lauf für diesen Bereich an.** Das schützt vor einem nicht verbundenen Ordner. Wer die Bilder wirklich entfernt hat, startet einmal mit `--accept-missing`.

## Vorschaubilder

Der Lauf erzeugt je Bild und Video zwei JPEG-Dateien und eine Durchschnittsfarbe. Er liest jedes Original dafür nur einmal.

| Stufe | Größe | Wofür |
| --- | --- | --- |
| Farbe | 6 Zeichen im Index | Sofort sichtbar, bis die Kachel da ist |
| Kachel | 320 × 320 Pixel | Zeitachse |
| Vorschau | höchstens 2016 Pixel | Großansicht |
| Große Fassung | alle Pixel, nur bei Formaten wie HEIC | Starkes Zoomen, weil viele Browser HEIC nicht kennen |

- Die Dateien heißen nach dem Fingerabdruck des Originals. Verschobene Bilder werden deshalb nicht neu berechnet, und exakte Duplikate teilen sich die Vorschau.
- Vorschaubilder enthalten keine Metadaten, also auch keinen Ort. Farben sind nach sRGB umgerechnet.
- Nach einem vollständigen Lauf verschwinden die Vorschaubilder gelöschter Originale.

## Zeitachse

1. `/api/overview` nennt die Anzahl der Bilder je Monat. Damit steht die Höhe der ganzen Zeitachse sofort fest.
2. `/api/years/{jahr}` liefert Nummer, Zeit, Farbe und Maße der Bilder eines Jahres.
3. `/api/packs/{monat}/{nummer}/{version}` liefert bis zu 100 Kacheln auf einmal.

Der Dienst stellt die Pakete beim Abruf zusammen. Die Version ergibt sich aus dem Inhalt: Der Browser darf ein Paket dauerhaft behalten, und nach einem Lauf lädt er nur geänderte Monate neu. Passt die Version nicht mehr, antwortet der Dienst mit 409, und die App holt den neuen Stand.

Die App zeichnet nur die sichtbaren Bilder und bricht Abrufe ab, die nach einem Sprung nicht mehr gebraucht werden.

## Navigation

Vier Reiter, auf dem Handy unten, ab 900 Pixel Breite als Seitenleiste. `web/src/navigation.tsx` ordnet jede Seite einem Reiter zu.

- **Sammlungen** enthält alles, was man ansieht, zum Beispiel Alben und Karte. Eine neue Art braucht nur einen Eintrag in `collections()`.
- **Aufgaben** enthält alles, was man entscheidet, zum Beispiel doppelte Bilder. Eine neue Art braucht nur einen Eintrag in `tasksIn()`. Die Zahl am Reiter zählt Arten, nicht Bilder, und wird je Lauf einmal geladen, kurz nach der Zeitachse.

Was am Rand des Bildschirms klebt, rechnet den Platz der Navigation über die CSS-Variablen `--below` und `--beside` ein.

## Ohne Verbindung

Ein Service Worker hält die App und den letzten Stand auf dem Gerät, siehe `web/src/offline.ts`. Ohne VPN oder bei ausgeschaltetem Pi öffnet sich so die Zeitachse mit allem, was das Gerät schon geladen hatte.

- **Der Dienst geht vor.** Der gespeicherte Stand erscheint nur, wenn der Dienst nicht oder erst nach vier Sekunden antwortet. Die App sagt das und versucht es alle 20 Sekunden erneut.
- **Gespeichert sind** die App selbst, die Übersicht, geöffnete Jahre und Favoriten. Kacheln und Vorschauen kommen aus dem Zwischenspeicher des Browsers. Suche, Alben und Änderungen brauchen eine Verbindung.
- **Beim Abmelden verschwindet der Stand vom Gerät,** ebenso, sobald der Dienst eine Anmeldung ablehnt. Ein verlorenes Gerät, das nie wieder eine Verbindung bekommt, behält ihn. Davor schützt nur die Gerätesperre.
- **Nach einem Update** lädt die App sich und den Stand neu, damit beides zusammenpasst.

## Tempo

Gemessen wird mit 50.400 künstlichen Einträgen ohne Bilddateien. Darauf beruhen zwei Regeln:

- **Abfragen wählen zuerst vor.** Die Sichten `visible` und `dated` haben keinen Index. Wo es geht, sucht eine innere Abfrage deshalb die Nummern der Bilder in den Tabellen dahinter.
- **Teure Antworten bleiben im Speicher,** siehe `service/answers.py`. Sie gelten, bis ein neuer Lauf fertig ist oder jemand etwas ändert, und immer nur für dieselben Bereiche.

## Großansicht

`/api/photos/{nummer}/preview` liefert die große Vorschau. Der Browser fragt jedes Mal nach, ob sie noch gilt, und lädt sie nur bei einer Änderung neu.

`gestures.ts` deutet Finger, Maus und Trackpad, `zoom.ts` rechnet. Beide kennen die Oberfläche nicht und lassen sich ohne Browser testen. Im Dokument liegen immer nur das gezeigte Bild und seine Nachbarn.

## Originale

`/api/photos/{nummer}/file` liefert die Originaldatei unverändert und mit ihrem Namen. Zum Teilen erzeugt dagegen das Gerät selbst eine neue JPEG-Fassung, siehe `export.ts`: gedreht wie in der App, mit dem gültigen Datum, aber ohne Ort und Kamera. Ist das Original nicht erreichbar, nimmt es die Vorschau. So muss der Dienst keine Bilder rechnen.

`/api/photos/{nummer}/original` liefert alle Pixel eines Fotos oder ein Video, auch in Teilen. Die App fragt erst danach, wenn jemand so weit hineinzoomt, dass die Vorschau zu grob wird, oder ein Video startet.

- Gibt es eine große oder umgewandelte Fassung, kommt sie. Sonst liest der Dienst das Original, und zwar nur lesend.
- Die App nennt nur die Bildnummer, nie einen Pfad. Der Dienst prüft den Bereich, folgt keinen Verknüpfungen und liefert nur Dateien, deren Größe zum Index passt.
- Ist der Datenspeicher aus, antwortet der Dienst mit 503. Zeitachse und Großansicht funktionieren weiter.

`/api/photos/{nummer}/info` nennt alle Angaben zu einem Bild mit ihrer Quelle.

Dazu kommen alle Metadaten der Datei, auch die, mit denen Picstead nichts anfängt: EXIF, GPS, IPTC, XMP, Kommentare und die Angaben in Videos. `nightly/metadata.py` liest sie nach dem Veröffentlichen, höchstens eine Stunde je Lauf. Sie liegen in `metadata.db`, weil sie viel Platz brauchen und die Hauptdatenbank bei jedem Lauf kopiert wird. Die Blöcke der Hersteller (MakerNote) sind nicht dokumentiert und fehlen deshalb.

## Live Photos

Handys speichern ein Live Photo als Bild und kurzes Video mit gleichem Namen. `nightly/live.py` verbindet beide, wenn sie im selben Ordner liegen, das Video höchstens 5 Sekunden dauert und die Aufnahmezeiten sich nicht widersprechen. Das Video hat dann keinen eigenen Eintrag: Zeitachse, Alben und Papierkorb behandeln beide als eine Aufnahme. `/api/photos/…/live` liefert es zum Abspielen. Ohne FFmpeg ist die Dauer unbekannt, dann bleiben beide getrennt.

## Videos

Picstead ruft ein getrennt installiertes FFmpeg auf. Ohne FFmpeg laufen nur Videos, die der Browser ohnehin kennt, und sie haben kein Standbild. Wird es später installiert, liest der nächste Lauf die Videos noch einmal.

- **Nur echte Videodateien.** Eine Abspielliste mit der Endung `.avi` könnte sonst Dateien aus fremden Bereichen einbinden. Erlaubt sind deshalb nur bestimmte Formate und nur die eine Datei.
- **Alte Formate wandelt der Lauf in MP4 um**, höchstens in Full HD. Das geschieht nach dem Veröffentlichen, damit neue Fotos nicht warten. Reicht die Zeit nicht, geht es in der nächsten Nacht weiter.
- H.264, HEVC, VP9 und AV1 in MP4 oder MOV bleiben, wie sie sind. HEVC von neueren Handys spielt nicht jeder Browser ab.

## Orte

Der Lauf sucht zu jeder GPS-Angabe den Ort in den mitinstallierten Daten von GeoNames. Er fragt keinen Dienst im Internet, die Position verlässt das Gerät also nicht. Liegt ein Bild innerhalb einer Stadt, gilt die Stadt und nicht der Stadtteil, sonst der nächste Ort im Umkreis von 40 Kilometern. Wie groß eine Stadt ist, schätzt der Lauf aus der Einwohnerzahl.

Die Ortsdaten belegen beim Nachschlagen einige hundert MB Arbeitsspeicher. Der Lauf lädt sie nur, wenn es Bilder mit neuer Position gibt. Deutsche Namen stehen in `names_de.json`, das `backend/tools/build_german_names.py` erzeugt.

### Geschätzte Orte

Bilder ohne Position erhalten nach Möglichkeit den Ort anderer Bilder desselben Bereichs, siehe `estimates.py`. Zuerst zählt dieselbe Kamera im Umkreis von drei Stunden, dann dasselbe Ereignis, möglichst am selben Tag. Mindestens vier von fünf Bildern müssen im selben Ort liegen, sonst bleibt die Angabe leer. Empfangene Bilder tragen die Zeit des Versands, für sie zählt nur das Ereignis. Ordner über mehr als 31 Tage gelten nicht als Ereignis.

Eine Schätzung ist in der App als „vermutlich“ gekennzeichnet, erscheint nicht auf der Karte und entsteht bei jedem Lauf neu. Der Filter „Ort geschätzt“ zeigt alle.

### Orte von Hand

`/api/places` gibt bis zu 500 Bildern einen Ort, siehe `service/locations.py`. Protokoll ist `place_change`, der aktuelle Stand `photo_place`. Ein Ort von Hand zählt mehr als die Position in der Datei und erscheint auf der Karte in der Ortsmitte.

Zur Auswahl stehen alle 235.000 Orte aus GeoNames. Der Lauf schreibt sie einmal nach `towns.db`, damit der Dienst die Ortsdaten nicht laden muss. Haben mehrere Orte eines Landes denselben Namen, nennt die App eine große Stadt in der Nähe. Die Sicherung der Handangaben enthält die verwendeten Orte selbst.

GeoNames kennt dort nur Orte ab 500 Einwohnern, und auch einige größere Gemeinden fehlen. Solche Orte lassen sich neu anlegen, mit einem Nachbarort oder Koordinaten für die Karte. Andere Personen sehen einen eigenen Ort nur, wenn er zu einem Bild gehört, das sie sehen dürfen.

Ein eigener Ort mit Koordinaten gilt auf Wunsch auch für alle Aufnahmen im Umkreis, siehe `service/nearby.py`. Der Lauf kann Handangaben nicht lesen, deshalb ordnet der Dienst zu: einmal nach jedem Lauf und nach jeder Änderung an Orten oder Bereichen. Das Ergebnis steht in `near_place`.

- **Nur im selben Bereich:** Der Umkreis gilt in den Bereichen, in denen jemand den Ort für ein Bild gewählt hat. Der Name aus einem privaten Bereich erscheint so nicht bei gemeinsamen Bildern.
- **Der nächste eigene Ort gewinnt**, und ein Ort von Hand am einzelnen Bild zählt mehr. Hat kein Bild den Ort mehr von Hand, endet auch der Umkreis.
- Geschätzte Orte von Bildern ohne Position richten sich weiter nach GeoNames.

## Verwaltung

Die Routen stehen in `service/admin.py`, die Seite in `web/src/admin-page.tsx`.

- **Recht und Passwort.** Nur Konten mit `admin` kommen heran. Jede Änderung braucht zusätzlich das Passwort, das 15 Minuten lang gilt. Das eigene Konto kann sich das Recht nicht nehmen, so bleibt immer jemand übrig.
- **Speicherorte** liegen in `settings/areas.json`, siehe `picstead/areas.py`. Nur der Dienst schreibt die Datei. Der Lauf liest sie und prüft noch einmal, ob jeder Ordner in der Konfiguration oder unterhalb von `photo_roots` steht. Ist sie beschädigt, hören beide auf, statt zu den alten Mitgliedern zurückzukehren.
- **Nur Mitglieder ändern einen Bereich.** Entfernte Bereiche bleiben in der Datei. So bekommt ein Ordner seine alte Kennung zurück, und niemand holt sich den entfernten privaten Ordner einer anderen Person.
- **Stand und Protokoll** schreibt der Lauf nach `progress.json` und `run-log.jsonl`, siehe `run_status.py`. Ob er noch lebt, zeigt seine Sperre. Jede Meldung trägt die Bereiche, deren Pfade sie nennt. Wer nicht dazugehört, sieht nur, dass es eine Meldung gab.
- **„Jetzt einlesen“** ändert nur die Datei `settings/run-request`. Den Lauf startet systemd über `picstead-run.path`, mit denselben Grenzen wie nachts.

### Hinweise

Wer verwaltet, sieht über der Zeitachse, wenn seit zweieinhalb Tagen kein Lauf fertig wurde, die Handangaben sich nicht kopieren lassen oder das Backup der Fotos zu alt ist. Das Backup macht ein anderes Programm. Picstead kennt davon nur die Zeit einer Datei (`service/backup.py`) und schaut alle zehn Minuten in einem eigenen Thread nach, damit ein hängender Datenspeicher die App nicht aufhält.

## Hilfe durch einen anderen Rechner

`picstead assist` macht auf einem schnelleren Rechner einen eigenen vollständigen Lauf mit eigenem Index. Danach legt es je Inhalt eine Datei in den Übergabeordner, siehe `nightly/handover.py`: Angaben, Vorschaubilder, Merkmale von Gesichtern und Bildinhalten, Metadaten und umgewandelte Videos.

- **Der Lauf auf dem Gerät bleibt zuständig.** Er liest jedes Original weiterhin selbst und bildet den Fingerabdruck. Nur unter genau diesem Fingerabdruck sucht er ein Ergebnis. Fehlt es, rechnet er selbst.
- **Ergebnisse sind fremde Eingaben.** Bilder öffnet der getrennte Bildprozess, und nur als JPEG in der erwarteten Größe. Zahlen, Datumsangaben und Merkmale müssen plausibel sein. Sonst verwirft der Lauf die Datei und rechnet selbst.
- **Version und Modell müssen übereinstimmen.** Nach einem Update auf nur einem der Geräte bleiben die Ergebnisse liegen.
- Der Übergabeordner ist für den Lauf schreibgeschützt. Der andere Rechner räumt seine Dateien nach 30 Tagen auf.

## Schnittstelle für KI-Programme

`/mcp` spricht das [Model Context Protocol](https://modelcontextprotocol.io/specification/2026-07-28) in der Fassung vom 28. Juli 2026 und in den älteren ab März 2025. Das Protokoll steht in `service/mcp.py`, die vier Abfragen in `service/mcp_tools.py`.

- **Ab Werk aus.** Ohne `[mcp]` antwortet der Dienst mit 404.
- **Nur aus dem Heimnetz.** Geprüft wird die Adresse, die der Proxy auf demselben Gerät gesehen hat. Anfragen von Webseiten fremder Herkunft lehnt der Dienst ab.
- **Je Programm ein Schlüssel,** siehe `service/ai_access.py`. Gespeichert ist nur sein Fingerabdruck. Er gilt für ausgewählte Bereiche und endet, wenn jemand ihn widerruft oder das Passwort ändert. Die Anmeldung im Browser gilt hier nicht.
- **Nur lesen, nur Angaben.** Bilder, Koordinaten, Dateinamen und Namen von Personen kommen in keiner Antwort vor. Wer einen Namen kennt, kann danach suchen.
- **Protokoll:** Die letzten 500 Abfragen je Schlüssel bleiben gespeichert, die App zeigt 50.

## Suche

`/api/search?q=` liefert die Treffer in derselben Form wie ein Jahr, höchstens die neuesten 10.000. `/api/tiles/{lauf}?ids=` liefert dazu Pakete mit bis zu 100 Kacheln. In der App stellt `search.ts` die Treffer wie eine kleine Bibliothek dar. Zeitachse und Großansicht sind deshalb dieselben wie bei allen Fotos.

- Jedes Wort muss passen, und zwar zum Datum, zum Ort oder zu einem Ordnernamen. Es genügt der Anfang eines Wortes.
- Datumsangaben gehen als Jahr, Zeitraum, Monat, Tag oder Jahreszeit, zum Beispiel „2024 bis 2026“, „August 2027“, „24.12.“ oder „Winter“.
- Orte lassen sich auf Deutsch, Englisch und in der Landessprache finden, mit und ohne Umlaute.
- Bilder ohne GPS-Angabe sind über ihren Ordnernamen zu finden.
- Dazu kommen Filter für Bereich, Kamera, Art und fehlende Angaben. „Ohne Datum“ findet Bilder, deren Aufnahmezeit unbekannt ist. „Datum widersprüchlich“ findet Bilder, deren Quellen mehr als einen Monat auseinanderliegen, bei Kamera und Dateiname mehr als einen Tag, siehe `picstead/conflicts.py`. Das Dateidatum zählt dabei nicht mit.

## Alben

Alben entstehen aus Ordnern, siehe `picstead/albums.py`. Aus `20270802_Urlaub_Hallstatt` wird das Album „Urlaub Hallstatt“ vom 2. August 2027.

- Unterordner eines Ereignisses gehören zum Album. Sonst zählt der nächste Ordner mit einem Namen. Ordner für Jahre und Monate und solche von Kameras wie `DCIM` sind keine Alben.
- Die Kennung entsteht aus Bereich und Ordner. Wird ein Ordner umbenannt, ist es ein neues Album.
- Die App öffnet ein Album als Suche mit `album=`. Titelbild ist ein Favorit, sonst das erste Bild.
- **Eigene Alben** stehen in `changes.db`: `album_change` ist das Protokoll, `own_album` und `own_album_photo` folgen daraus. Ein eigenes Album gehört zu dem Bereich seiner Bilder. Alle, die den Bereich sehen, können es ändern. Dateien bleiben, wo sie sind.
- **Die Auswahl bleibt beim Wechsel der Seite** (`collecting-hook.tsx`), damit sich Bilder aus mehreren Ansichten sammeln lassen. Erst eine Aktion, „Fertig“ oder ein Neuladen beendet sie. Was nur zu einer Seite passt, etwa „Aus Album“, gibt es nur, wenn alle Bilder dort ausgewählt wurden.
- `/api/changes/many` ändert bis zu 500 ausgewählte Bilder auf einmal, entweder alle oder keines. Weil jemand die Bilder ausgewählt hat, darf dabei auch die letzte Kopie in den Papierkorb. Bei einem Stapel in der Zeitachse schickt die App für Album und Papierkorb alle seine Bilder.

## Reisen

`/api/trips` schlägt Alben für Reisen vor, auch für solche mit mehreren Orten, siehe `service/trips.py`.

- **Zuhause** sind je Jahr die Gegenden mit Bildern aus den meisten Wochen, dazu weitere mit mindestens acht Wochen, etwa bei den Großeltern. Ein Umzug stört deshalb nicht. Ohne mindestens vier Wochen mit Ortsangabe gibt es keine Vorschläge.
- **Eine Reise** beginnt mit dem ersten Bild weiter als 60 km entfernt und endet mit dem ersten wieder daheim oder nach zwei Tagen ohne Ortsangabe, auf weiten Reisen nach vier. Seetage beenden sie also nicht. Sie braucht zehn Bilder an mindestens zwei Tagen.
- **Stationen** sind Orte mit mindestens drei Bildern. Orte im Umkreis von 15 km zählen als eine. Liegen mindestens drei weit auseinander und gibt es Bilder fernab jedes Ortes, schlägt die App „Kreuzfahrt“ als Namen vor. Das ist nur eine Vermutung.
- **Gesendete Bilder** ohne Kamera und ohne Ort bleiben außen vor, ebenso Bilder von daheim.
- Gibt es schon ein Album mit weitgehend denselben Bildern, erscheint kein Vorschlag. Eine Ablehnung gilt für alle im Bereich und steht in `changes.db`.

## Änderungen von Hand

Favoriten, Drehungen und der Papierkorb stehen in `changes.db`, die nur der Dienst schreibt. Originale und Index bleiben unverändert.

- **Das Protokoll ist die Wahrheit.** Die Tabelle `change` wächst nur. Der aktuelle Stand in `edit` lässt sich daraus jederzeit neu erzeugen. Rückgängig ist einfach eine weitere Änderung.
- **Die letzte Änderung gilt.** Es zählt die Reihenfolge beim Dienst, nicht die Uhr des Geräts.
- **Doppelt gesendet schadet nicht.** Die App gibt jeder Änderung eine zufällige Kennung und darf sie nach einem Netzfehler noch einmal schicken.
- **Die Zuordnung überlebt einen Verlust der Hauptdatenbank.** Jeder Eintrag nennt auch Fingerabdruck und Pfad des Bildes.
- **Favoriten gelten je Bild**, also für alle Mitglieder des Bereichs. Das Protokoll hält fest, von wem sie stammen.

Die App zeigt eine Änderung sofort und nimmt sie zurück, wenn sie sich nicht speichern lässt. Die Drehung kommt zu der aus EXIF hinzu, und erst der Browser wendet sie an.

Ist `storage.log_copy` gesetzt, kopiert der Dienst die Datei höchstens einmal je Minute dorthin, sobald sich etwas geändert hat. Er schreibt zuerst eine vollständige Kopie auf dem eigenen Gerät, denn eine Datenbank darf nicht über eine Netzwerkfreigabe benutzt werden. `picstead restore` setzt eine Kopie wieder ein. Hat ein neuer Index andere Bildnummern vergeben, findet es die Bilder über Bereich, Pfad und Fingerabdruck.

### Ein Bild in einem anderen Bereich

`/api/areas` ordnet Bilder einem anderen Bereich zu, zum Beispiel einem privaten, siehe `service/area_changes.py`. Das gilt sofort. Die Datei bleibt liegen, bis der Lauf eines Tages verschieben darf.

- **Der gültige Bereich** steht in den Sichten `dated` und `visible`. Jede Abfrage, die entscheidet, wer ein Bild sieht, muss sie nutzen. `timeline` und `photo` kennen nur den Bereich, in dem die Datei liegt.
- **Kopien und andere Fassungen** desselben Bilds ziehen mit, sonst bliebe es für andere sichtbar.
- **Gesichter** verlassen dabei ihre Gruppe. Ein Name, der danach im privaten Bereich entsteht, wirkt so nicht auf den gemeinsamen. Bekannte Namen bleiben auf beiden Seiten.
- **Alben** gehören zu einem Bereich. Ein Bild fehlt dort, solange es anderswo ist.
- Jede Person kann nur zwischen ihren eigenen Bereichen wechseln und nur eigene Wechsel rückgängig machen.
- **Grenze:** Im Ordner auf dem Datenspeicher ist die Datei weiter zu sehen, ebenso ihr Name in Meldungen des Laufs.

## Beschreibungen

- **Aus der Datei:** `nightly/captions.py` wählt aus den Metadaten Titel, Beschreibung und Stichwörter. Texte, die nur die Kamera nennen, etwa „SONY DSC“, zählen nicht.
- **Von Hand:** `/api/captions` schreibt einen eigenen Text, siehe `service/captions.py`. Er ersetzt den aus der Datei in der Anzeige und gilt auch für Kopien im selben Bereich. Die Suche kennt beide.
- **Dateinamen:** Die Suche findet „IMG_1234“ oder „IMG_1234.jpg“, auch nur die Nummer, sofern sie kein Jahr ist.

## Schlagwörter

`/api/tags` gibt bis zu 500 Bildern ein Schlagwort oder nimmt es weg, siehe `service/tags.py`. Die Antwort nennt nur die Bilder, bei denen sich wirklich etwas geändert hat. So nimmt „Rückgängig“ niemandem ein älteres Schlagwort weg.

- Ein Schlagwort gibt es, solange ein Bild es trägt. Groß- und Kleinschreibung spielen keine Rolle.
- **Protokoll** ist `tag_change`, der aktuelle Stand steht in `photo_tag`.
- Die freie Suche findet Schlagwörter wie Orte, also auch mit den ersten Buchstaben. Der Filter `tag=` verlangt genau dieses eine.
- Vorschläge nennen nur Schlagwörter aus Bereichen, die jemand sehen darf.

## Wer hat fotografiert

Es zählt die erste bekannte Angabe, siehe `service/photographers.py`:

1. ein Name von Hand für dieses Bild (`by_change`, aktueller Stand `photo_by`)
2. die Person, der die Kamera zu dieser Zeit zugeordnet ist (`owner_change`, aktueller Stand `camera_owner`)
3. der Name in der Datei, den manche Kameras eintragen

Eine Zuordnung gilt je Bereich und nur dort, wo es Bilder dieser Kamera gibt. So verrät sie nichts über Kameras in einem privaten Bereich. Eine Kamera ist nur ihr Modell. Zwei gleiche Modelle lassen sich deshalb nur über den Zeitraum oder von Hand unterscheiden.

## Personen

Die Suche nach Personen ist ausgeschaltet, bis `[faces]` in der Konfiguration sie einschaltet. Der Code dafür wird vorher nicht geladen, seine Bibliotheken sind ein eigener Zusatz (`--extra models`).

- **Lauf:** `nightly/faces.py` sucht in den großen Vorschaubildern neuer Inhalte nach Gesichtern, höchstens `minutes` je Lauf. Danach gruppiert er je Bereich neu, damit ein privater Bereich nie in einen gemeinsamen wirkt.
- **Merkmale** stehen nur in `faces.db`. Der Dienst öffnet die Datei nie, und sie gehört nicht zum veröffentlichten Stand. Dort stehen nur Rechtecke und Nummern der Gruppen. Beim Ausschalten löscht der nächste Lauf die Datei.
- **Namen** gehören zu den Handangaben. Protokoll ist `face_change`, der aktuelle Stand `face_label`, siehe `service/people.py`. Ein Eintrag verweist auf eine Stelle in einem Bild und nicht auf Merkmale oder Gruppen, deshalb übersteht er ein anderes Modell.
- Ein Name gilt für die ganze Gruppe oder nur für ein Gesicht. Der Eintrag für ein einzelnes Gesicht hat Vorrang. „Niemand“ ist ein leerer Name.
- In der Großansicht erscheint ein Name, solange die Maus über dem Gesicht steht, siehe `web/src/face-names.tsx`. Auf dem Handy stehen die Namen in den Angaben.
- Eine Person ist, wie ein Schlagwort, nur ihr Name. Zwei Gruppen mit demselben Namen sind eine Person.

### Ein anderes Modell

Das Modell zum Vergleichen ist austauschbar. Es muss im Format ONNX vorliegen, ein ausgerichtetes Gesicht als `1 × 3 × 112 × 112` annehmen und eine Reihe von Zahlen liefern. So rechnen SFace, ArcFace und verwandte Modelle.

| Einstellung in `[faces]` | Bedeutung |
| --- | --- |
| `recognizer` | Pfad der Datei, lesbar für den Lauf |
| `same` | Ab dieser Ähnlichkeit (0 bis 1) gelten Gesichter als gleich. Jedes Modell braucht einen eigenen Wert. |
| `mean`, `scale` | Das Modell erhält `(Farbwert - mean) / scale`. |
| `bgr` | `true`, wenn es Blau vor Rot erwartet |

Nach einem Wechsel verwirft der Lauf alle Merkmale und sucht neu. Die Namen bleiben.

## Bildinhalte

Auch diese Suche ist ausgeschaltet, bis `[contents]` sie einschaltet.

- **Ein Modell beschreibt jedes Bild** als Reihe von Zahlen, siehe `nightly/contents.py`. Es bekommt nur die Kachel. Die Zahlen bleiben in `contents.db`.
- **Die Wörter sind vorbereitet.** `tools/build_words.py` hat aus `tools/words.txt` mit dem passenden Textmodell `data/words.npy` berechnet. Der Pi braucht deshalb kein Textmodell, und die Wörter sind deutsch, obwohl das Modell Englisch gelernt hat. Neue Wörter wirken nach dem nächsten Lauf, ohne die Bilder neu zu beschreiben.
- **Ein Bild erhält höchstens sechs Wörter.** Es zählt, wie ähnlich ein Wort dem Bild ist und wie ungewöhnlich das für dieses Wort ist. An 4.000 Fotos aus COCO erprobt, waren 84 % der Wörter richtig, und 66 % der größeren Dinge wurden gefunden. Seltene Dinge erkennt es schlechter.
- **Die Suche** vergleicht ganze Wörter mit höchstens zwei Buchstaben mehr. „Hund“ findet so auch „Hunde“, „Bahn“ aber nicht „Bahnhof“.

Modell und Wörter gehören zusammen. Wer das Modell wechselt, muss die Wörter neu berechnen.

### Modelle im Lauf

Die Schritte mit einem Modell laufen am Ende und in einem eigenen Prozess, siehe `nightly/apart.py`. Neue Bilder sind dann schon zu sehen, und ein Absturz der Bibliotheken hält den Lauf nicht auf. Die Ergebnisse erscheinen als zweiter Stand.

## Zählerstände

Auch das ist ausgeschaltet, bis `[meters]` es einschaltet. Es braucht `[contents]`, denn gelesen werden nur Bilder mit dem Wort „Zähler“.

- **Zwei kleine Modelle lesen Text**, siehe `nightly/textmodel.py`. Gedrucktes erkennen sie gut, den Stand selbst oft nicht: Anzeigen spiegeln, und Rollen stehen zwischen zwei Ziffern.
- **Die Einheit zeigt, wo der Stand ist.** `nightly/meterreading.py` sucht „kWh“ oder „m³“ und liest die Stelle links davon 30-mal, jeweils etwas anders ausgeschnitten. Die häufigste Antwort gilt. Sind sich weniger als 60 % einig, heißt der Stand unsicher.
- **Zweirichtungszähler** zeigen Bezug (1.8.0) und Einspeisung (2.8.0) abwechselnd. Ohne lesbaren Code fragt die App nach.
- **Wasserzähler** mit Rollen hinter gewölbtem Glas liest Picstead nicht zuverlässig. Ihren Stand trägt man von Hand ein. Ist die Art für eine Zählernummer einmal bekannt, gilt sie für alle Bilder dieses Zählers.
- **Verläufe** ordnet `service/meters.py` nach Art, Zählernummer und Zählwerk. Ein Zähler läuft nie rückwärts: Stände, die nicht in die längste steigende Reihe passen, sind markiert und zählen nicht zum Verbrauch.
- **Ausblenden** kann jedes Konto für sich. Betroffen sind nur Bilder mit bekanntem Stand. In Suche und Alben bleiben sie.

## Datum von Hand

`/api/dates` legt das Aufnahmedatum für bis zu 500 Bilder fest, siehe `service/taken.py`. Möglich sind ein eingegebenes Datum, die Angabe einer bestimmten Quelle, etwa des Ordnernamens, und die Rückkehr zur automatischen Wahl.

- **Es genügt das Jahr.** `2005-00` steht für ein Jahr ohne Monat und sortiert sich hinter dessen Januar ein.
- **Protokoll** ist `taken_change`, der aktuelle Stand steht in `taken`. Rückgängig nennt die Kennung der früheren Änderung, und jedes Bild bekommt zurück, was vorher galt.
- **Die Sichten `dated` und `visible` setzen das Datum ein.** Deshalb gilt es sofort in Zeitachse, Suche, Alben und Rückblicken. Stapel und Live Photos bildet der nächtliche Lauf weiter aus den Angaben der Dateien.
- Bilder mit gleichem Datum ohne Uhrzeit stehen in der Reihenfolge ihrer Dateinamen.
- **Verschieben** ändert alle gewählten Aufnahmen um dieselbe Zeit, etwa wenn die Uhr der Kamera falsch ging. Aufnahmen ohne Uhrzeit bleiben, wie sie sind.

### Widersprüchliches Datum

Nennen Kamera, Dateiname oder Ordner sehr verschiedene Tage, wartet das Bild unter „Aufgaben“ auf eine Entscheidung, siehe `service/date_rules.py`. Ab wann zwei Angaben sich widersprechen, steht in `conflicts.py`.

- **Gruppen** haben denselben Ordner, dieselbe Kamera und dieselben Quellen. Eine Entscheidung gilt für alle Bilder der Gruppe. Größere Gruppen stehen vorn.
- **Eine Regel** lautet etwa „Ordnername vor Kamera“. Sie gilt für einen Bereich, aber nur bei Bildern, deren Quellen sich widersprechen, auch bei künftigen. Ein Datum von Hand geht jeder Regel vor. Passen mehrere Regeln, gewinnt die genauere Quelle.
- **Das Änderungsdatum der Datei** steht nicht zur Wahl, weil es sich bei jedem Kopieren ändert. Von Hand lässt es sich weiter übernehmen.
- **Protokoll** ist `date_rule_change`, die geltenden Regeln stehen in `date_rule`. Was sie für jedes Bild bedeuten, rechnet der Dienst nach jedem Lauf und jeder Änderung einmal aus und merkt es sich in `ruled_date`.

## Duplikate und Papierkorb

`/api/cleanup` nennt Bilder, die im selben Bereich mehrfach mit genau demselben Inhalt liegen. Vorgeschlagen wird, einen Favoriten zu behalten, sonst die Kopie in einem Ereignisordner, danach die in einem Jahres- oder Monatsordner.

- **Der Papierkorb ist nur eine Markierung.** Der Dienst blendet markierte Bilder überall aus. Die Datei bleibt an ihrem Ort, bis jemand das endgültige Löschen bestätigt.
- **Die letzte Kopie bleibt sichtbar.** Der Dienst lehnt es ab, sie in den Papierkorb zu legen. Eine andere Fassung desselben Bilds zählt dabei als Kopie. Beim Aussortieren und bei ausgewählten Bildern geht das trotzdem, weil dort jemand das Bild selbst bestimmt.
- **Abfragen nach Bildern nutzen die Sicht `visible`**, nicht die Tabelle `timeline`. Nur so bleibt der Papierkorb ausgeblendet.
- Der Stand, den die App vergleicht, besteht aus der Nummer des Laufs und der letzten Änderung an Papierkorb, Stapeln oder Daten. Ändert er sich, lädt die App neu.

### Endgültig löschen

Der Dienst kann nicht löschen. Er schreibt den bestätigten Auftrag nach `settings/trash.json` (`service/trash_requests.py`), und der nächste Lauf führt ihn aus, bevor er die Ordner liest (`nightly/emptying.py`). Der Lauf vertraut dem Auftrag nicht, sondern prüft alles selbst:

1. **Erlaubnis:** Nur Bereiche unter `[trash]` in der Konfiguration. Die App kann das nicht ändern.
2. **Frist:** 30 Tage seit dem letzten Mal, dass das Bild in den Papierkorb kam.
3. **Dieselbe Datei:** Nummer, Ort, Größe, Zeit und der vollständige Inhalt müssen stimmen. Nummern sind zufällig, deshalb passt nach dem Verlust des Index kein alter Auftrag mehr.
4. **Noch gewollt:** Direkt vor jedem Bild sieht der Lauf nach, ob es noch im Auftrag steht. Zurückholen nimmt es erst aus dem Auftrag und dann aus dem Papierkorb. Gelingt das Erste nicht, scheitert beides sichtbar.
5. **Protokoll:** Jede Datei steht in `trash_file`, bevor sie verschwindet. Nach einem Abbruch sieht der nächste Lauf, was schon gelöscht ist.

Bei einem Live Photo werden zuerst beide Dateien geprüft, dann verschwindet das Video und zuletzt das Bild. Bilder, die in der App zu einem anderen Bereich gehören als ihre Datei, bleiben. Die Nummer eines gelöschten Bilds bleibt bekannt. Deshalb liegt es wieder im Papierkorb, falls die Datei zurückkommt, und wird nicht von selbst noch einmal gelöscht.

## Andere Fassungen

`nightly/versions.py` findet dasselbe Bild in verschiedenen Dateien, etwa verkleinert von einem Messenger oder aus HEIC umgewandelt. Verglichen wird nur innerhalb eines Bereichs.

- **Kandidaten** haben fast dieselben 64 Bit wie bei den Stapeln und dasselbe Seitenverhältnis. Nennen beide eine Aufnahmezeit aus EXIF, muss sie gleich sein.
- **Danach entscheidet das Bild selbst:** Die Kacheln dürfen sich an keiner Stelle deutlich unterscheiden. Eine Serie fällt deshalb heraus, weil sich Kamera oder Personen etwas bewegen. Die Grenze ist mit 117 freien Fotos erprobt. Fast einfarbige Bilder lassen sich so nicht beurteilen.
- **Ergebnisse bleiben gespeichert** (`comparison`), damit der Lauf nur neue Bilder vergleicht, höchstens 10 Minuten pro Nacht.
- **Vergleichen** zeigt zwei Fassungen nebeneinander (`compare.tsx`). Zoomen und Verschieben gelten für beide. Das geht auch mit zwei ausgewählten Bildern.
- Die App schlägt vor, die Fassung mit den meisten Bildpunkten zu behalten. `distinct` hält fest, dass jemand auch die anderen behalten will.

## Import aus einer Cloud

Unter `[import]` in der Konfiguration steht, in welche Bereiche der Lauf kopieren darf. Der Dienst sieht nur Zahlen.

1. **Prüfen** (`nightly/import_check.py`): Nach dem Einlesen sieht der Lauf jede neue Datei des Exports einmal an und merkt sich Prüfsumme und Merkmale in `import.db`. Daraus entsteht das Ergebnis in `import_file`, neu berechnet, sobald sich Export oder Bestand ändern. Erst wenn alle Dateien gelesen sind, steht fest, welche Fassung die beste ist.
2. **Verglichen** wird mit dem Bereich selbst und mit Bereichen, die alle seine Mitglieder ohnehin sehen. Sonst verriete das Ergebnis etwas über fremde private Bilder. Gelöschte Bilder erkennt der Lauf an der Prüfsumme, kleinere Fassungen davon an Aufnahmezeit und Merkmal (`deleted_look`). Ein Vorschaubild bleibt dafür nicht liegen.
3. **Auftrag** (`service/import_requests.py`): Die Bestätigung gilt für genau ein Ergebnis, festgehalten in einer Prüfsumme. Was im Papierkorb liegt, weiß nur der Dienst und schreibt es dazu.
4. **Kopieren** (`nightly/importing.py`): Die Datei entsteht unter einem versteckten Namen und bekommt ihren eigenen erst, wenn die Prüfsumme stimmt. Nichts wird überschrieben, ein vergebener Name bekommt eine Nummer. Jeder Schritt steht vorher in der Datenbank. Nach dem Einlesen vergleicht der Lauf die Prüfsumme noch einmal. Höchstens die halbe Laufzeit geht ins Kopieren, damit die Bilder in derselben Nacht erscheinen.
5. **Angaben von Google** (`nightly/takeout.py`, `nightly/told.py`) gehören zum Inhalt einer Datei (`told`) und gelten als eigene Quelle `export`. Beim Datum kommt sie nach Kamera, Dateiname und Videodatei und vor dem Ordner.

Ein Video gehört zu einem Live Photo, wenn es neben einem Bild gleichen Namens liegt und höchstens fünf Sekunden dauert. Ist das Bild schon da, bleibt auch das Video im Export.

## Vergleich mit einem fremden Ordner

`picstead compare`, siehe `nightly/import_preview.py`, sagt vor einem Import, welche Bilder neu, doppelt oder besser als im Bestand sind. Es nutzt dieselben Regeln wie die Suche nach anderen Fassungen, liest nur und speichert nichts.

`picstead check-backup`, siehe `nightly/restore_test.py`, vergleicht Dateien aus einer Probe-Rücksicherung mit den Prüfsummen im Index. Welche Stelle im Bestand zum Ordner gehört, zeigen die Dateien mit gleichem Inhalt und gleichem Namen. Das Ergebnis liegt ohne Dateinamen in `restore-test.json` und erscheint in der Verwaltung.

## Einsortieren

`/api/sorting`, siehe `service/sorting.py`, zeigt, in welchen Ordner jedes Bild käme.

- **Ereignisse:** Ein eigenes Album über höchstens 60 Tage wird zu `2027/20270802_Urlaub_Hallstatt`. Gehört ein Bild zu mehreren, zählt das kürzeste.
- **Alles andere** käme nach Aufnahmedatum in einen Monatsordner wie `2027/2027-08`.
- **Es bleiben** Bilder in Ereignisordnern, in anderen Ordnern mit Namen und Bilder ohne Datum. Ordner wie „Eingang“ oder „MobileBackup“ gelten nicht als Name. Einzelne Ordner mit Namen lassen sich freigeben, dann gilt für ihre Bilder dasselbe wie für alle anderen. Unterordner mit eigenem Namen stehen einzeln zur Wahl. Auf Wunsch zeigt die Vorschau auch, wie vorhandene Ereignisordner in ihr Jahr kämen.
- **Gibt es den Dateinamen schon,** bekäme die Datei eine Nummer. Bild und Video eines Live Photos bleiben zusammen.

Verschieben kann nur `nightly/moving.py`, und nur in Bereichen, die unter `[sorting]` in der Konfiguration stehen. Die App kann diese Liste nicht ändern.

1. **Auftrag:** Jemand bestätigt die Vorschau. Eine Prüfsumme stellt sicher, dass es genau die gezeigte ist. Der Dienst schreibt den Auftrag ins Protokoll (`sort_change`, `sort_move`) und legt ihn dem Lauf als `sorting.json` in den Ordner der Einstellungen.
2. **Plan:** Der Lauf übernimmt jede Datei einzeln in seine Datenbank, bevor sich etwas bewegt. Dem Auftrag vertraut er nicht: Pfade müssen im Bereich bleiben, und Größe, Zeit und Prüfsumme müssen zum Index passen.
3. **Verschieben:** Dateien werden nur umbenannt, nie kopiert, überschrieben oder gelöscht. Was zusammengehört, zieht gemeinsam um oder gar nicht.
4. **Abhaken:** Danach ändert der Lauf die Pfade im Index. Die Bildnummern bleiben, und nichts muss neu gelesen werden. Brach der letzte Lauf dazwischen ab, sieht der nächste an den Dateien, wie weit er kam.

Fehlt das Schreibrecht oder der Ordner, wartet der Auftrag. Rückgängig ist ein neuer Auftrag in die Gegenrichtung und entfernt auch die dafür angelegten, leeren Ordner. Zwischen Bereichen verschiebt der Lauf noch nichts, und der Papierkorb bleibt eine Markierung.

## Aussortieren

`/api/review/screenshots` und `/api/review/blurry` nennen Bilder, die jemand einzeln durchsehen kann. Entschieden wird immer von Hand. Favoriten und Bilder mit der Entscheidung „Behalten“ erscheinen dort nicht mehr.

- **Screenshots** erkennt der Dienst am Dateinamen. Dazu kommen PNG-Dateien ohne Kameraangabe im Format eines Handybildschirms.
- **Unschärfe** misst der nächtliche Lauf an den Vorschaubildern, höchstens 20 Minuten pro Nacht. Er vergleicht feine mit groben Details in den am besten gezeichneten Stellen, damit ein unscharfer Hintergrund nicht stört. Die Grenze ist vorsichtig gewählt: Verwackelte Bilder rutschen oft durch, dafür erscheinen kaum scharfe.

## Stapel

Der Lauf fasst Bilder desselben Moments zusammen, zum Beispiel eine Serie. Die Zeitachse zeigt davon nur das Titelbild. Suche und „Aufräumen“ zeigen weiter jedes Bild.

- **Zeit und Aussehen zählen:** Die Bilder stammen von derselben Kamera, liegen höchstens 20 Sekunden auseinander und sehen sich ähnlich. Dafür vergleicht `nightly/stacks.py` je Bild 64 Bit, berechnet aus der Kachel, und die Durchschnittsfarbe. Die Grenzwerte sind nur mit künstlichen Bildern erprobt.
- **Ein Stapel bleibt in seinem Bereich** und ist nur eine Ansicht. Dateien ändern sich nicht.
- **Korrekturen gehören zu Bildern, nicht zu Stapeln.** `cover` wählt das Titelbild, `split` beginnt bei einem Bild einen neuen Stapel. Auflösen heißt, bei jedem Bild zu trennen. So bleiben Korrekturen gültig, wenn ein späterer Lauf andere Bilder findet.
- **Bearbeitete Fassungen** liegen mit ihrem Original auf einem Stapel, wenn der Name es verrät: `IMG_E1234.JPG` gehört zu `IMG_1234.HEIC`, `Zoo-bearbeitet.jpg` zu `Zoo.jpg`. Beide müssen im selben Ordner liegen und, falls bekannt, dieselbe Aufnahmezeit haben.
- Ohne Auswahl liegt die bearbeitete Fassung oben, sonst das älteste Bild.

## Karte

Die Karte braucht keinen Kartendienst. Niemand außerhalb erfährt also, wo Fotos entstanden sind oder welche Gegend jemand ansieht. Dafür zeigt sie nur Grenzen, größere Seen und Orte, keine Straßen.

- `/api/positions` nennt die Aufnahmeorte, zusammengefasst auf etwa einen Kilometer. Die Suche nimmt mit `box=` einen Kartenausschnitt an.
- `map.ts` rechnet, `map-drawing.ts` zeichnet auf eine Leinwand. Die Fotos darüber sind normale Schaltflächen. Liegen sie zu dicht, fasst die App sie zusammen.
- `web/src/data/map.json` erzeugt `backend/tools/build_map.py` aus Natural Earth.

## An diesem Tag

`/api/memories?today=` nennt für jedes frühere Jahr ein Bild vom selben Kalendertag, Favoriten zuerst. Das Datum schickt die App, weil ihre Zeitzone zählt. Bilder ohne Datum bleiben außen vor.

## Collagen und Rückblicke

`/api/highlights?today=` nennt dazu bis zu vier weitere Vorschläge, siehe `service/highlights.py`.

- **Reisen** erscheinen in späteren Jahren zur selben Zeit, mit vier Tagen Spielraum.
- **Collagen** gibt es zu Personen, ausgewählten Bildinhalten, demselben Monat und den Favoriten früherer Jahre. Ein Thema braucht zwölf Bilder. Screenshots, unscharfe Bilder und doppelte Dateien bleiben außen vor.
- **Der Zufall** hängt nur von Tag und Thema ab. Die Vorschläge bleiben also einen Tag gleich, ohne dass der Dienst sie speichert.
- **Die App zeichnet** die Collage selbst auf eine Leinwand. Erst beim Teilen oder Herunterladen entsteht eine Datei, und die liegt auf dem Gerät.
- „Nicht mehr vorschlagen“ gilt je Konto und lässt sich unter „Konto“ zurücknehmen.

## Was noch fehlt

- Beim Import auch Beschreibungen übernehmen und Alben für Bilder, die schon da sind
- Dateien zwischen Bereichen verschieben
