from fastapi.testclient import TestClient
from PIL import Image

from picstead.library import UNDATED, open_library
from picstead.nightly.run import run

from .conftest import Library, sign_in


def test_photos_without_a_date_come_last(client: TestClient, library: Library) -> None:
    folder = library.photos / "shared" / "Alte Bilder"
    folder.mkdir()
    for name in ("c", "a", "b"):
        Image.new("RGB", (40, 30), "red").save(folder / f"{name}.png")
    run(library.config)
    sign_in(client, "ben")

    month, _ = client.get("/api/overview").json()["months"][-1]
    assert month == UNDATED
    year = client.get("/api/years/0000").json()
    [version] = year["packs"][UNDATED]
    assert client.get(f"/api/packs/{UNDATED}/0/{version}").status_code == 200
    infos = [client.get(f"/api/photos/{photo[0]}/info").json() for photo in year["photos"]]
    ours = [info for info in infos if info["folder"] == "Alte Bilder"]
    assert [info["name"] for info in ours] == ["a.png", "b.png", "c.png"]
    # The date of the file stays visible as a hint.
    assert ours[0]["takenSource"] is None
    assert [claim["source"] for claim in ours[0]["claims"]] == ["file"]

    found = client.get("/api/search?unknown=date").json()["photos"]
    assert [photo[0] for photo in found] == [photo[0] for photo in year["photos"]]
    assert client.get("/api/search?q=1990 bis 2100&unknown=date").json()["total"] == 0


def test_known_photos_lose_the_date_of_their_file(library: Library) -> None:
    Image.new("RGB", (40, 30), "red").save(library.photos / "shared" / "a.png")
    run(library.config)
    # As stored by earlier versions
    connection = open_library(library.config.library_dir)
    connection.execute(
        "UPDATE file SET taken_at = '2027-08-03T12:00:00', taken_source = 'file'"
        " WHERE path = 'a.png'"
    )
    connection.execute("ALTER TABLE timeline DROP COLUMN path")
    connection.execute("ALTER TABLE file DROP COLUMN sharpness")
    connection.execute("DROP TABLE live")
    connection.execute("ALTER TABLE timeline DROP COLUMN live")
    connection.execute("DROP TABLE face")
    connection.execute("DROP TABLE similar_group")
    for table in ("taught_face", "face_raw", "face_model"):
        connection.execute(f"DROP TABLE {table}")
    connection.execute("ALTER TABLE timeline DROP COLUMN conflict")
    connection.execute("ALTER TABLE timeline DROP COLUMN estimated")
    connection.execute("ALTER TABLE timeline DROP COLUMN artist")
    connection.execute("ALTER TABLE stack DROP COLUMN rank")
    connection.execute("DROP TABLE content")
    connection.execute("DROP TABLE content_word")
    connection.execute("DROP TABLE reading")
    connection.execute("DROP TABLE caption")
    imports = ("import_export", "import_file", "import_request", "told", "deleted_look")
    sorting = ("sort_request", "sort_move", "made_folder")
    for table in (*sorting, "trash_request", "trash_file", *imports):
        connection.execute(f"DROP TABLE {table}")
    connection.execute("DROP INDEX timeline_album")
    connection.execute("ALTER TABLE timeline DROP COLUMN album")
    connection.execute("DROP TABLE album")
    connection.execute("DROP TABLE comparison")
    connection.execute("DROP TABLE version")
    connection.execute("PRAGMA user_version = 7")
    connection.close()

    connection = open_library(library.config.library_dir)
    row = connection.execute("SELECT * FROM file WHERE path = 'a.png'").fetchone()
    connection.close()
    assert (row["taken_at"], row["taken_source"]) == (None, None)
