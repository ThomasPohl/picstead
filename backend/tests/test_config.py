from pathlib import Path
from typing import Any

import pytest

from picstead.areas import AreaStore
from picstead.config import ConfigError, load_config, parse_config


def settings(**changes: Any) -> dict[str, Any]:
    area = {"id": "a", "name": "A", "path": "photos/a", "members": ["Anna"]}
    return {"storage": {"library": "lib", "service": "srv"}, "areas": [area], **changes}


def test_example_is_valid() -> None:
    config = load_config(Path(__file__).parents[2] / "config.example.toml")
    assert config.secure_cookies
    assert config.host == "127.0.0.1"
    assert [area.id for area in config.areas if "ben" in area.members] == ["gemeinsam"]


def test_paths_are_relative_to_the_file(tmp_path: Path) -> None:
    config = parse_config(settings(), tmp_path)
    assert config.areas[0].path == tmp_path / "photos" / "a"


def test_user_names_ignore_case(tmp_path: Path) -> None:
    config = parse_config(settings(), tmp_path)
    assert AreaStore(config).for_user(" ANNA ")
    assert not AreaStore(config).for_user("ben")


@pytest.mark.parametrize(
    "changes",
    [
        {"areas": []},
        {"storage": {"library": "lib", "service": "srv", "settings": "photos/a"}},
        {"storage": {"library": "lib", "service": "srv", "photo_roots": [1]}},
        {"run": {"on_request": True}},
        {"storage": {"library": "lib"}},
        {"storage": {"library": "photos/a/lib", "service": "srv"}},
        {"server": {"port": "8420"}},
        {"server": {"port": True}},
        {"server": {"secure_cookie": False}},
        {"areas": [{"id": "../x", "name": "A", "path": "p", "members": []}]},
        {
            "areas": [
                {"id": "a", "name": "A", "path": "p", "members": []},
                {"id": "b", "name": "B", "path": "p/private", "members": []},
            ]
        },
    ],
)
def test_mistakes_are_rejected(changes: dict[str, Any], tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        parse_config(settings(**changes), tmp_path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "none.toml")
