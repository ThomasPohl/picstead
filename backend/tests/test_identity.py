from picstead.nightly.identity import Known, match


def known(id: str, path: str, sha: str, missing: bool = False) -> Known:
    return Known(id, path, sha, missing)


def test_swapped_names_keep_their_numbers() -> None:
    one, two = known("1", "a.jpg", "A"), known("2", "b.jpg", "B")
    result = match([one, two], {"a.jpg": "B", "b.jpg": "A"})
    assert sorted((photo.id, path) for photo, path in result.moved) == [
        ("1", "b.jpg"),
        ("2", "a.jpg"),
    ]
    assert not result.added and not result.missing and not result.changed


def test_duplicates_are_told_apart_by_name() -> None:
    one, two = known("1", "x/a.jpg", "A"), known("2", "x/b.jpg", "A")
    result = match([one, two], {"y/b.jpg": "A", "y/a.jpg": "A"})
    assert {(photo.id, path) for photo, path in result.moved} == {
        ("1", "y/a.jpg"),
        ("2", "y/b.jpg"),
    }


def test_copy_gets_its_own_number() -> None:
    result = match([known("1", "a.jpg", "A")], {"a.jpg": "A", "copy.jpg": "A"})
    assert [photo.id for photo in result.unchanged] == ["1"]
    assert result.added == ["copy.jpg"]


def test_edited_file_keeps_its_number() -> None:
    result = match([known("1", "a.jpg", "A")], {"a.jpg": "B"})
    assert [photo.id for photo in result.changed] == ["1"]


def test_returning_photo_gets_its_old_number() -> None:
    result = match([known("1", "a.jpg", "A", missing=True)], {"b.jpg": "A"})
    assert [(photo.id, path) for photo, path in result.moved] == [("1", "b.jpg")]


def test_new_photo_does_not_inherit_from_a_missing_one() -> None:
    result = match([known("1", "a.jpg", "A", missing=True)], {"a.jpg": "B"})
    assert result.added == ["a.jpg"]


def test_undecided_photo_is_left_alone() -> None:
    result = match([known("1", "a.jpg", "A")], {}, undecided={"a.jpg"})
    assert not result.missing and not result.changed
