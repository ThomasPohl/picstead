# Licenses of the dependencies

Picstead is licensed under Apache-2.0. The repository contains no foreign code, the libraries are downloaded during the installation. Last checked: 31 December 2026.

## In operation

| Library | License | Fits? |
| --- | --- | --- |
| FastAPI, Pydantic | MIT | Yes |
| Starlette, Uvicorn | BSD-3-Clause | Yes |
| Pillow | MIT-CMU | Yes |
| pi-heif | BSD-3-Clause, contains libheif and libde265 under LGPL-3.0 | Yes, as a replaceable, separately installed library |
| defusedxml | PSF-2.0 | Yes |
| geonamescache | MIT, contains data of GeoNames under CC BY 4.0 | Yes, with attribution |
| cryptography, for notifications | Apache-2.0 or BSD-3-Clause, contains OpenSSL under Apache-2.0 | Yes |
| cffi, pycparser, for cryptography | MIT-0, BSD-3-Clause | Yes |
| ONNX Runtime, only for people, contents and meters | MIT | Yes |
| NumPy, only for people, contents and meters | BSD-3-Clause, contains OpenBLAS (BSD) and runtime libraries of GCC with their exception for finished programs | Yes |
| Preact | MIT | Yes |

Whoever later distributes Picstead as a finished package with all libraries has to meet the conditions of the LGPL and include the texts of the licenses.

## Place data

The towns are from [GeoNames](https://www.geonames.org/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The license demands attribution, which is on the page “Account” of the app. The German names of towns and countries in `names_de.json` are from [Natural Earth](https://www.naturalearthdata.com/) and in the public domain. The English ones in `web/src/data/english.json` are from GeoNames.

## Map data

Borders, lakes and towns in `web/src/data/map.json` are also from Natural Earth and in the public domain.

## Models for faces

`picstead models` downloads two models from [OpenCV Zoo](https://github.com/opencv/opencv_zoo) and checks their checksums. They are not in the repository.

| Model | Purpose | License |
| --- | --- | --- |
| YuNet | Find faces | MIT |
| SFace | Compare faces | Apache-2.0 |

Both licenses apply to the files of the models themselves. The photos with which they were trained have conditions of their own. The well-known models of InsightFace are only released for non-commercial research, so Picstead neither contains nor downloads them. Whoever enters a model of their own checks its license themselves.

## Model for contents

`picstead models` downloads OpenCLIP ViT-B/32, trained with LAION-2B, in the ONNX version of the project [CLIP-as-service](https://github.com/jina-ai/clip-as-service). [OpenCLIP](https://github.com/mlfoundations/open_clip) including this model is under MIT, CLIP-as-service under Apache-2.0. The authors have published the model for research and advise checking it for one's own purpose before any use.

`words.npy` contains numbers that Picstead has computed with this model from its own list of words `backend/tools/words.txt`. Values for comparison come from 4,000 photos of the dataset [COCO](https://cocodataset.org/). The photos themselves are not part of Picstead.

## Models for meter readings

`picstead models` downloads two small models of PP-OCRv6 from [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR): one finds lines of text, one reads them. Their ONNX version comes from the Python package [RapidOCR](https://github.com/RapidAI/RapidOCR). Both projects are under Apache-2.0. Picstead only uses the two model files from the package, not the code.

## HEIC

`pi-heif` can only read HEIC. The related package `pillow-heif` also contains the encoder x265, which is under GPL-2.0. Its finished packages therefore count as GPL-2.0 as a whole. Picstead only needs it to create artificial HEIC photos for tests. It is in the development group `testdata` and must not become a dependency in operation.

HEIC uses the video format HEVC, for which patents apply in some countries. This is independent of the license of the code and has to be checked before distributing finished packages.

## Video

For videos, Picstead calls FFmpeg as a program of its own if it is installed on the device. Depending on its build, FFmpeg is under LGPL or GPL, with the encoder x264 under GPL. Picstead does not contain it and does not link to it. Whoever distributes both together, for example as a container, also has to meet the conditions of FFmpeg.

## New dependencies

Before adding one, check the license of the library and of the parts it contains, for Python packages also the file `LICENSES_bundled.txt`. GPL and AGPL do not fit in operation.
