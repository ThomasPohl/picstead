import numpy as np
from PIL import Image, ImageDraw

from picstead.nightly.textmodel import _cut, _regions, smallest_rectangle


def test_regions_and_their_rectangles() -> None:
    picture = Image.new("L", (120, 80))
    draw = ImageDraw.Draw(picture)
    draw.rectangle((5, 5, 24, 14), fill=255)
    tilted = [(60, 20), (100, 40), (95, 50), (55, 30)]
    draw.polygon(tilted, fill=255)
    # Two parts that only meet further down
    draw.line([(10, 40), (10, 70), (30, 70), (30, 40)], fill=255)
    found = [smallest_rectangle(region) for region in _regions(np.asarray(picture) > 0)]
    assert len(found) == 3
    assert found[0] == ((5, 5), (24, 5), (24, 14), (5, 14))
    assert found[1] is not None
    assert np.allclose(found[1], tilted, atol=1.5)
    assert smallest_rectangle(np.array([[3, 1, 9]])) is None, "only a line"


def test_cut_turns_a_tilted_part() -> None:
    picture = Image.new("RGB", (100, 100), "white")
    corners = ((20.0, 20.0), (80.0, 50.0), (70.0, 70.0), (10.0, 40.0))
    ImageDraw.Draw(picture).polygon(corners, fill="red")
    cut = _cut(picture, corners)
    assert abs(cut.width - 67) <= 1
    assert abs(cut.height - 22) <= 1
    inner = np.asarray(cut)[3:-3, 3:-3]
    assert (inner == (255, 0, 0)).all()
