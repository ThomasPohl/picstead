"""Builds data/words.json and data/words.npy from words.txt, the words for contents.

    uv run python tools/build_words.py visual.onnx textual.onnx bpe_simple_vocab_16e6.txt.gz PHOTOS

The models are those of nightly/contents.py, textual.onnx lies next to visual.onnx. The file
with word parts comes from https://github.com/openai/CLIP (MIT). PHOTOS is a folder with
some thousand JPEG files of all kinds, for example from the COCO dataset. They show how
similar any photo is to each word, so that rare words need the same evidence as common ones.
"""

import gzip
import html
import json
import re
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image, ImageOps

from picstead.nightly.contentmodel import ContentModel, Floats

WORDS = Path(__file__).with_name("words.txt")
TARGET = Path(__file__).parents[1] / "src" / "picstead" / "data"
SENTENCES = ("a photo of {}.", "{}.", "a snapshot of {}.", "{} in a family photo album.")
LONGEST = 77
# How much an unusual similarity counts
RARE = 0.01


class Tokens:
    """Splits English text into the numbers that the model knows. Only for plain letters."""

    def __init__(self, file: Path) -> None:
        with gzip.open(file, "rt", encoding="utf-8") as text:
            lines = text.read().split("\n")
        pairs = [tuple(line.split()) for line in lines[1 : 49152 - 256 - 2 + 1]]
        printable = [*range(33, 127), *range(161, 173), *range(174, 256)]
        letters = [chr(code) for code in printable]
        letters += [chr(256 + number) for number in range(256 - len(printable))]
        known = [*letters, *(f"{letter}</w>" for letter in letters), *map("".join, pairs)]
        self._numbers = {part: number for number, part in enumerate(known)}
        self._ranks = {pair: rank for rank, pair in enumerate(pairs)}
        self._start, self._end = len(known), len(known) + 1

    def encode(self, text: str) -> list[int]:
        words = re.findall(r"'s|[a-z]+|[0-9]|[^\sa-z0-9]+", html.unescape(text).lower())
        return [self._start, *(part for word in words for part in self._parts(word)), self._end]

    def _parts(self, word: str) -> list[int]:
        parts = [*word[:-1], f"{word[-1]}</w>"]
        while len(parts) > 1:
            pairs = list(pairwise(parts))
            best = min(pairs, key=lambda pair: self._ranks.get(pair, len(self._ranks)))
            if best not in self._ranks:
                break
            joined: list[str] = []
            for part in parts:
                if joined and (joined[-1], part) == best:
                    joined[-1] += part
                else:
                    joined.append(part)
            parts = joined
        return [self._numbers[part] for part in parts]


def describe_texts(model: Path, tokens: Tokens, texts: list[str]) -> Floats:
    session = onnxruntime.InferenceSession(str(model))
    found = []
    for start in range(0, len(texts), 64):
        rows = [tokens.encode(text) for text in texts[start : start + 64]]
        numbers = np.array([row + [0] * (LONGEST - len(row)) for row in rows], np.int32)
        mask = np.array([[1] * len(row) + [0] * (LONGEST - len(row)) for row in rows], np.int32)
        found.append(session.run(None, {"input_ids": numbers, "attention_mask": mask})[0])
    return unit(np.concatenate(found))


def describe_photos(model: Path, folder: Path) -> Floats:
    describer = ContentModel(model)
    files = sorted(folder.glob("*.jpg"))
    found = []
    for start in range(0, len(files), 32):
        images = []
        for file in files[start : start + 32]:
            with Image.open(file) as image:
                # Like the tiles that the nightly run uses
                images.append(ImageOps.fit(image.convert("RGB"), (320, 320)))
        found.append(describer.describe(images))
    return np.concatenate(found)


def unit(rows: Floats) -> Floats:
    lengths: Floats = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / lengths


def main(visual: str, textual: str, parts: str, photos: str) -> None:
    lines = WORDS.read_text(encoding="utf-8").splitlines()
    words, texts = [], []
    for line in lines:
        if not line or line.startswith("#"):
            continue
        german, english, descriptions = line.split("|")
        name, *others = (word.strip() for word in german.split(","))
        words.append(
            {
                "name": name,
                "others": others,
                "english": [word.strip() for word in english.split(",")],
            }
        )
        texts.append(
            [form.format(part.strip()) for part in descriptions.split(";") for form in SENTENCES]
        )
    flat = [text for group in texts for text in group]
    found = describe_texts(Path(textual), Tokens(Path(parts)), flat)
    ends = np.cumsum([len(group) for group in texts])[:-1]
    vectors = unit(np.stack([group.mean(axis=0) for group in np.split(found, ends)]))

    usual = describe_photos(Path(visual), Path(photos)) @ vectors.T
    mean, spread = usual.mean(axis=0), usual.std(axis=0)
    # score = similarity + RARE * (similarity - mean) / spread
    weights = vectors * (1 + RARE / spread)[:, None]
    table = np.column_stack([weights, -RARE * mean / spread])
    np.save(TARGET / "words.npy", table.astype("<f2"))
    text = json.dumps(words, ensure_ascii=False, indent=0) + "\n"
    (TARGET / "words.json").write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(words)} words, {len(usual)} photos")


if __name__ == "__main__":
    main(*sys.argv[1:])
