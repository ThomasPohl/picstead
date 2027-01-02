"""Command line: `picstead serve`, `run`, `assist`, `models`, `user`, `restore`, `read-entries`,
`send`, `publish`, `share`, `compare`, `check-backup` and `testdata`."""

import argparse
import csv
import getpass
import io
import logging
import os
import sys
from dataclasses import replace
from pathlib import Path

from picstead.config import ConfigError, load_config, normalize_user
from picstead.database import DatabaseError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="picstead")
    parser.add_argument("--config", type=Path, help="path to the TOML configuration")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("serve", help="start the web service")

    run = commands.add_parser("run", help="index all areas once")
    run.add_argument("--max-minutes", type=float, help="stop reading new files after this time")
    run.add_argument(
        "--accept-missing", action="store_true", help="continue although many photos are gone"
    )

    assist = commands.add_parser("assist", help="do heavy work in advance for another device")
    assist.add_argument("--max-minutes", type=float, help="stop reading new files after this time")
    assist.add_argument("--again", action="store_true", help="hand over all results once more")

    commands.add_parser("models", help="download the models for people and contents")

    user = commands.add_parser("user", help="manage accounts")
    actions = user.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    for action in ("add", "password", "remove"):
        actions.add_parser(action).add_argument("name")
    admin = actions.add_parser("admin", help="let an account manage Picstead in the web app")
    admin.add_argument("name")
    admin.add_argument("--off", action="store_true", help="take this right away again")

    restore = commands.add_parser("restore", help="put a copy of the change log back in place")
    restore.add_argument("copy", type=Path, help="file such as changes-2027-08-14.db")

    commands.add_parser("read-entries", help="read back the entries that lie next to the photos")

    commands.add_parser("share", help="show shared albums to guests")

    commands.add_parser("publish", help="pass meter readings on through MQTT")

    commands.add_parser("send", help="send waiting notifications to phones")

    compare = commands.add_parser(
        "compare", help="show what an import of a folder would bring, without changing anything"
    )
    compare.add_argument("folder", type=Path, help="for example an unpacked export from a cloud")
    compare.add_argument("--csv", action="store_true", help="print a table with all files")

    check = commands.add_parser(
        "check-backup", help="compare files brought back from a backup with the library"
    )
    check.add_argument("folder", type=Path, help="where the files were restored to")
    check.add_argument("--all", action="store_true", help="print the names of all files")

    testdata = commands.add_parser("testdata", help="create a folder with artificial photos")
    testdata.add_argument("folder", type=Path, help="new or empty folder")
    testdata.add_argument("--count", type=int, default=200, help="number of ordinary photos")
    testdata.add_argument("--size", type=int, default=1600, help="longer edge in pixels")
    testdata.add_argument("--seed", type=int, default=1, help="same seed, same photos")
    testdata.add_argument("--no-heic", action="store_true", help="write JPEG instead of HEIC")
    return parser


def main(arguments: list[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Imports are local so that the service starts without image libraries.
    try:
        match options.command:
            case "serve":
                return _serve(options)
            case "run":
                return _run(options)
            case "assist":
                return _assist(options)
            case "models":
                return _models(options)
            case "user":
                return _user(options)
            case "restore":
                return _restore(options)
            case "read-entries":
                return _read_entries(options)
            case "share":
                return _share(options)
            case "publish":
                return _publish(options)
            case "send":
                return _send(options)
            case "compare":
                return _compare(options)
            case "check-backup":
                return _check_backup(options)
            case _:
                return _testdata(options)
    except (ConfigError, DatabaseError) as error:
        return _fail(error)


def _fail(error: object) -> int:
    print(f"Error: {error}", file=sys.stderr)
    return 1


def _serve(options: argparse.Namespace) -> int:
    import uvicorn

    from picstead.service.app import create_app

    config = load_config(options.config)
    if config.web_dir is not None and not (config.web_dir / "index.html").is_file():
        return _fail(f"No web app in {config.web_dir}. Build it first or remove server.web.")
    uvicorn.run(create_app(config), host=config.host, port=config.port, server_header=False)
    return 0


def _run(options: argparse.Namespace) -> int:
    from picstead.nightly.run import RunError, run

    config = load_config(options.config)
    if sys.platform != "win32":
        os.nice(10)  # other services on the same device go first
    try:
        state = run(config, max_minutes=options.max_minutes, accept_missing=options.accept_missing)
    except RunError as error:
        return _fail(error)
    return 1 if state == "failed" else 0


def _assist(options: argparse.Namespace) -> int:
    from picstead.nightly.handover import hand_over
    from picstead.nightly.run import RunError, run

    config = load_config(options.config)
    if not config.helper:
        return _fail("First set folder in [helper] of the configuration")
    if config.helper.only:
        return _fail("helper.only is for the other device, not for this one")
    if not config.helper.folder.is_dir():
        return _fail(f"{config.helper.folder} is not available")
    try:
        # Photos may come and go here. Only the other device needs to be careful about that.
        alone = replace(
            config,
            helper=None,
            sorting=frozenset(),
            trash=frozenset(),
            imports=None,
            entries=frozenset(),
        )
        run(alone, max_minutes=options.max_minutes, accept_missing=True)
        new = hand_over(config, again=options.again)
    except (RunError, OSError) as error:
        return _fail(error)
    print(f"Handed over the results for {new} files.")
    return 0


def _models(options: argparse.Namespace) -> int:
    from picstead.nightly import contents, faces, meters
    from picstead.nightly.models import ModelError, download

    config = load_config(options.config)
    needed = [
        *(faces.MODELS if config.faces else ()),
        *([contents.MODEL] if config.contents else ()),
        *(meters.MODELS if config.meters else ()),
    ]
    if not needed:
        return _fail("First set enabled = true in [faces] or [contents] of the configuration")
    print("Downloading the models. This may take some minutes.")
    try:
        new = download(config.library_dir, needed)
    except (ModelError, OSError) as error:
        return _fail(error)
    print("The models are ready." if new else "The models were already there.")
    return 0


def _user(options: argparse.Namespace) -> int:
    from picstead.areas import AreaStore
    from picstead.service import accounts

    config = load_config(options.config)
    store = AreaStore(config)
    connection = accounts.open_accounts(config.service_dir)
    try:
        if options.action == "list":
            for row in accounts.all_accounts(connection):
                print(row["name"] + (" (admin)" if row["admin"] else ""))
        elif options.action == "admin":
            accounts.set_admin(connection, options.name, not options.off)
        elif options.action == "remove":
            accounts.remove_user(connection, options.name)
            store.forget_user(options.name)
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Repeat password: "):
                return _fail("The passwords differ")
            name = normalize_user(options.name)
            if options.action == "add":
                # Whoever sets Picstead up creates the first account.
                first = not accounts.list_users(connection)
                accounts.add_user(connection, name, password, admin=first)
                if first:
                    print(f"{name} can manage Picstead in the web app.")
            else:
                accounts.set_password(connection, name, password)
            if not store.for_user(name):
                print(f"Note: {name} is not a member of any area yet.")
    except accounts.AccountError as error:
        return _fail(error)
    finally:
        connection.close()
    return 0


def _restore(options: argparse.Namespace) -> int:
    from picstead.service.restore import RestoreError, restore

    try:
        photos, unknown = restore(load_config(options.config), options.copy)
    except RestoreError as error:
        return _fail(error)
    print(f"Restored the entries of {photos} photos.")
    if unknown:
        print(f"{unknown} of them are not in the index. If they appear later, restore again.")
    return 0


def _read_entries(options: argparse.Namespace) -> int:
    from picstead.service.read_entries import ReadError, read_entries

    try:
        report = read_entries(load_config(options.config))
    except ReadError as error:
        return _fail(error)
    print(f"Read new entries for {len(report.photos)} photos.")
    for file in report.damaged:
        print(f"Not readable, left out: {file}", file=sys.stderr)
    if report.waiting:
        print(
            f"{report.waiting} photos with entries are not in the index yet."
            " Execute this again after the next complete run."
        )
    return 0


def _share(options: argparse.Namespace) -> int:
    import uvicorn

    from picstead.service.guests import PAGE, create_guest_app

    config = load_config(options.config)
    if not config.sharing:
        return _fail("Sharing is not enabled in the configuration.")
    if config.web_dir is not None and not (config.web_dir / "share" / PAGE).is_file():
        return _fail(f"No page for guests in {config.web_dir}. Build the web app first.")
    app = create_guest_app(config.sharing, config.web_dir)
    # Without a log of requests, because their addresses are the keys to the albums
    uvicorn.run(
        app, host=config.host, port=config.sharing.port, server_header=False, access_log=False
    )
    return 0


def _publish(options: argparse.Namespace) -> int:
    from picstead.publish import publish_all

    config = load_config(options.config)
    if config.mqtt:
        # What is left waits for the next call.
        publish_all(config.mqtt)
    return 0


def _send(options: argparse.Namespace) -> int:
    from picstead.outbox import send_all

    config = load_config(options.config)
    if config.notifications:
        # What is left waits for the next call.
        send_all(config.notifications.outbox)
    return 0


def _compare(options: argparse.Namespace) -> int:
    from picstead.nightly.import_preview import PreviewError, compare, summary

    config = load_config(options.config)
    if sys.platform != "win32":
        os.nice(10)
    checked = []
    table = None
    if options.csv:
        # With the mark, spreadsheet programs recognize the encoding.
        if isinstance(sys.stdout, io.TextIOWrapper):
            sys.stdout.reconfigure(encoding="utf-8", newline="")
        print("\ufeff", end="")
        table = csv.writer(sys.stdout, delimiter=";")
        table.writerow(("file", "bytes", "result", "same as"))
    try:
        for one in compare(config, options.folder):
            checked.append(one)
            if table:
                table.writerow((one.path, one.size, one.result, one.same_as))
    except PreviewError as error:
        return _fail(error)
    print(summary(checked), file=sys.stderr if table else sys.stdout)
    return 0


def _check_backup(options: argparse.Namespace) -> int:
    from picstead.nightly.restore_test import CheckError, check, summary

    config = load_config(options.config)
    if sys.platform != "win32":
        os.nice(10)
    try:
        report = check(config, options.folder)
    except (CheckError, OSError) as error:
        return _fail(error)
    print(summary(report, None) if options.all else summary(report))
    return 0 if report.passed else 1


def _testdata(options: argparse.Namespace) -> int:
    from picstead.testdata import TestDataError, create

    try:
        create(
            options.folder,
            count=options.count,
            size=options.size,
            seed=options.seed,
            heic=not options.no_heic,
        )
    except TestDataError as error:
        return _fail(error)
    print(f"Created. Try: picstead --config {options.folder / 'config.toml'} run")
    return 0
