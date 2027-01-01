# Lizenzen der Abhängigkeiten

Picstead steht unter Apache-2.0. Das Repository enthält keinen fremden Code, die Bibliotheken werden bei der Installation geladen. Stand der Prüfung: 31. Dezember 2026.

## Im Betrieb

| Bibliothek | Lizenz | Passt? |
| --- | --- | --- |
| FastAPI, Pydantic | MIT | Ja |
| Starlette, Uvicorn | BSD-3-Clause | Ja |
| Pillow | MIT-CMU | Ja |
| pi-heif | BSD-3-Clause, enthält libheif und libde265 unter LGPL-3.0 | Ja, als austauschbare, getrennt installierte Bibliothek |
| defusedxml | PSF-2.0 | Ja |
| geonamescache | MIT, enthält Daten von GeoNames unter CC BY 4.0 | Ja, mit Namensnennung |
| ONNX Runtime, nur für Personen, Bildinhalte und Zähler | MIT | Ja |
| NumPy, nur für Personen, Bildinhalte und Zähler | BSD-3-Clause, enthält OpenBLAS (BSD) und Laufzeitbibliotheken von GCC mit deren Ausnahme für fertige Programme | Ja |
| Preact | MIT | Ja |

Wer Picstead später als fertiges Paket mit allen Bibliotheken weitergibt, muss die Bedingungen der LGPL erfüllen und die Lizenztexte beilegen.

## Ortsdaten

Die Orte stammen von [GeoNames](https://www.geonames.org/) unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.de). Die Lizenz verlangt eine Namensnennung, sie steht in der App auf der Seite „Konto“. Die deutschen Orts- und Ländernamen in `names_de.json` stammen aus [Natural Earth](https://www.naturalearthdata.com/) und sind gemeinfrei.

## Kartendaten

Grenzen, Seen und Orte in `web/src/data/map.json` stammen ebenfalls aus Natural Earth und sind gemeinfrei.

## Modelle für Gesichter

`picstead models` lädt zwei Modelle aus [OpenCV Zoo](https://github.com/opencv/opencv_zoo) und prüft ihre Prüfsummen. Sie liegen nicht im Repository.

| Modell | Aufgabe | Lizenz |
| --- | --- | --- |
| YuNet | Gesichter finden | MIT |
| SFace | Gesichter vergleichen | Apache-2.0 |

Beide Lizenzen gelten für die Modelldateien selbst. Die Bilder, mit denen sie trainiert wurden, haben eigene Bedingungen. Die bekannten Modelle von InsightFace sind nur für nicht kommerzielle Forschung freigegeben, Picstead liefert und lädt sie deshalb nicht. Wer ein eigenes Modell einträgt, prüft dessen Lizenz selbst.

## Modell für Bildinhalte

`picstead models` lädt OpenCLIP ViT-B/32, trainiert mit LAION-2B, in der ONNX-Fassung des Projekts [CLIP-as-service](https://github.com/jina-ai/clip-as-service). [OpenCLIP](https://github.com/mlfoundations/open_clip) steht samt diesem Modell unter MIT, CLIP-as-service unter Apache-2.0. Die Autoren haben das Modell für die Forschung veröffentlicht und raten, es vor jedem Einsatz für den eigenen Zweck zu prüfen.

`words.npy` enthält Zahlen, die Picstead mit diesem Modell aus der eigenen Wortliste `backend/tools/words.txt` berechnet hat. Vergleichswerte stammen aus 4.000 Fotos des Datensatzes [COCO](https://cocodataset.org/). Die Fotos selbst gehören nicht zu Picstead.

## Modelle für Zählerstände

`picstead models` lädt zwei kleine Modelle von PP-OCRv6 aus [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR): eines findet Textzeilen, eines liest sie. Sie stammen in der ONNX-Fassung aus dem Python-Paket [RapidOCR](https://github.com/RapidAI/RapidOCR). Beide Projekte stehen unter Apache-2.0. Aus dem Paket nutzt Picstead nur die beiden Modelldateien, nicht den Code.

## HEIC

`pi-heif` kann HEIC nur lesen. Das verwandte Paket `pillow-heif` enthält zusätzlich den Encoder x265, der unter GPL-2.0 steht. Seine fertigen Pakete gelten deshalb insgesamt als GPL-2.0. Picstead braucht es nur, um künstliche HEIC-Testbilder zu erzeugen. Es steht in der Entwicklungsgruppe `testdata` und darf keine Abhängigkeit im Betrieb werden.

HEIC verwendet das Videoformat HEVC, für das in manchen Ländern Patente gelten. Das ist unabhängig von der Lizenz des Codes und vor der Weitergabe fertiger Pakete zu prüfen.

## Video

Für Videos ruft Picstead FFmpeg als eigenes Programm auf, wenn es auf dem Gerät installiert ist. FFmpeg steht je nach Zusammenstellung unter LGPL oder GPL, mit dem Encoder x264 unter GPL. Picstead liefert es nicht mit und bindet es nicht ein. Wer beides zusammen weitergibt, zum Beispiel als Container, muss die Bedingungen von FFmpeg zusätzlich erfüllen.

## Neue Abhängigkeiten

Vor der Aufnahme Lizenz der Bibliothek und der mitgelieferten Teile prüfen, bei Python-Paketen auch die Datei `LICENSES_bundled.txt`. GPL und AGPL passen nicht in den Betrieb.
