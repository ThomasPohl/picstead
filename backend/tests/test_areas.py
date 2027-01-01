import json
from dataclasses import replace

import pytest

from picstead.areas import FILE, AreaError, AreaStore, with_current_areas
from picstead.config import Config, ConfigError
from picstead.library import open_snapshot
from picstead.nightly.run import run

from .conftest import Library


@pytest.fixture
def config(library: Library) -> Config:
    """Areas can be managed, and there are two more folders next to them."""
    settings = library.folder / "settings"
    settings.mkdir()
    for name in ("reisen", "scans"):
        (library.photos / name).mkdir()
    return replace(library.config, settings_dir=settings, photo_roots=(library.photos,))


def ids(config: Config, user: str) -> list[str]:
    return [area.id for area in AreaStore(config).for_user(user)]


def test_configuration_counts_until_the_first_change(library: Library, config: Config) -> None:
    store = AreaStore(config)
    assert store.load().active == library.config.areas
    assert store.version == 0
    added = store.add("anna", "Überall unterwegs", library.photos / "reisen", ["Anna", "ben"])
    assert added.id == "ueberall-unterwegs"
    assert added.members == {"anna", "ben"}
    assert store.version
    # Another process sees it too, for example the run.
    assert with_current_areas(config).areas == (*library.config.areas, added)
    with pytest.raises(AreaError, match="fixed"):
        AreaStore(library.config).add("anna", "X", config.areas[0].path, [])


def test_folder_has_to_be_inside_of_the_allowed_ones(library: Library, config: Config) -> None:
    store = AreaStore(config)
    (library.folder / "elsewhere").mkdir()
    for path, problem in (
        (library.folder / "elsewhere", "outside"),
        (library.photos / "reisen" / ".." / ".." / "elsewhere", "outside"),
        (library.photos / "gemeinsam" / "2027", "overlap"),
        (library.photos, "overlap"),
        (library.photos / "nothing", "missing"),
    ):
        with pytest.raises(AreaError, match=problem):
            store.add("anna", "X", path, ["anna"])


def test_link_cannot_lead_outside(library: Library, config: Config) -> None:
    (library.folder / "elsewhere").mkdir()
    try:
        (library.photos / "link").symlink_to(library.folder / "elsewhere", True)
    except OSError:
        pytest.skip("Windows allows links only to administrators")
    with pytest.raises(AreaError, match="outside"):
        AreaStore(config).add("anna", "X", library.photos / "link", ["anna"])


def test_run_does_not_trust_the_file(library: Library, config: Config) -> None:
    AreaStore(config).add("anna", "Reisen", library.photos / "reisen", ["anna"])
    assert config.settings_dir
    file = config.settings_dir / FILE
    content = json.loads(file.read_text(encoding="utf-8"))
    content["areas"][-1]["path"] = str(library.config.service_dir)
    file.write_text(json.dumps(content), encoding="utf-8")
    assert with_current_areas(config).areas == library.config.areas
    file.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError):
        with_current_areas(config)


def test_only_members_change_an_area(library: Library, config: Config) -> None:
    store = AreaStore(config)
    private = next(area for area in config.areas if area.members == {"anna"})
    with pytest.raises(AreaError, match="foreign"):
        store.change("ben", private.id, "Mine", private.path, ["ben"])
    with pytest.raises(AreaError, match="foreign"):
        store.remove("ben", private.id)
    # Nor is there a way around it after the area is gone.
    store.remove("anna", private.id)
    with pytest.raises(AreaError, match="overlap"):
        store.add("ben", "Mine", private.path, ["ben"])


def test_area_comes_back_with_its_photos(library: Library, config: Config) -> None:
    assert run(config) == "ok"
    with open_snapshot(config.library_dir) as snapshot:
        assert snapshot
        before = snapshot.execute("SELECT id FROM timeline ORDER BY id").fetchall()
    store = AreaStore(config)
    shared = config.areas[0]
    store.remove("anna", shared.id)
    assert shared.id not in ids(config, "anna")
    # A new area never gets the number of an old one.
    other = store.add("anna", shared.name, library.photos / "reisen", ["anna"])
    assert other.id != shared.id
    assert run(config) == "ok"
    assert store.add("anna", "Familie", shared.path, ["anna"]).id == shared.id
    assert run(config) == "ok"
    with open_snapshot(config.library_dir) as snapshot:
        assert snapshot
        assert snapshot.execute("SELECT id FROM timeline ORDER BY id").fetchall() == before


def test_removed_user_loses_every_area(config: Config) -> None:
    store = AreaStore(config)
    store.remove("anna", config.areas[0].id)
    store.forget_user("Anna")
    areas = store.load()
    assert not any("anna" in area.members for area in (*areas.active, *areas.removed))
