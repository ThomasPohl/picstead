"""Reads videos and converts old formats, using the separately installed program FFmpeg.

Picstead neither contains nor requires FFmpeg. Without it, videos have no picture in the
timeline, and only formats that browsers know can be played.
"""

import json
import logging
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from picstead.config import Config
from picstead.nightly.analyzer import Facts, clean_text
from picstead.nightly.handover import Handover
from picstead.nightly.progress import progress
from picstead.nightly.worker import ImageWorker
from picstead.previews import PreviewStore

log = logging.getLogger(__name__)

# Playlists disguised as videos could show files of other areas or open addresses. So only
# real video containers are read, whatever the name of the file says.
_CONTAINERS = "mov,mp4,avi,mpeg,mpegvideo,mpegts,asf,matroska"
_SAFE_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", _CONTAINERS)
_BROWSER_VIDEO = frozenset({"h264", "hevc", "vp9", "av1"})
_BROWSER_AUDIO = frozenset({"aac", "mp3", "opus", "ac3", "eac3"})
_LONGEST_CONVERSION = 2 * 60 * 60
_FREE_SPACE = 2_000_000_000  # stays free for previews and the database
_POSITION = re.compile(r"([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)")
_FIT = "scale=w='min(1920,iw)':h='min(1920,ih)'"


def available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def analyze(path: Path, worker: ImageWorker, timeout: float) -> Facts:
    """Facts about a video, and previews drawn from a frame near its start."""
    try:
        details = _probe(path, timeout)
        facts = _read(details)
        with tempfile.TemporaryDirectory() as folder:
            frame = Path(folder) / "frame.jpg"
            # The very first frame is often black.
            _ffmpeg(
                ["-ss", f"{min(1.0, (facts.duration or 0) / 3):.2f}", *_input(path)],
                ["-frames:v", "1", "-q:v", "2", "-f", "image2", str(frame)],
                timeout,
            )
            drawn = worker.analyze(frame)
    except subprocess.TimeoutExpired:
        return Facts(error="Timeout")
    except subprocess.CalledProcessError as error:
        return Facts(error=f"FFmpeg: {_last_line(error.stderr)}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return Facts(error=type(error).__name__)
    # FFmpeg already turned the frame upright, so it knows the visible size.
    facts.width, facts.height = drawn.width, drawn.height
    facts.images, facts.color, facts.error = drawn.images, drawn.color, drawn.error
    return facts


def take_over(connection: sqlite3.Connection, previews: PreviewStore, handed: Handover) -> None:
    """Videos that the helper converted"""
    rows = connection.execute("SELECT DISTINCT sha256 FROM file WHERE playable = 0").fetchall()
    for sha256 in (row["sha256"] for row in rows):
        video = None if previews.video(sha256) else handed.video(sha256)
        if video is None:
            continue
        try:
            size = video.stat().st_size
            if previews.free_space() < size + _FREE_SPACE:
                log.warning("Not enough space for the videos of the helper")
                return
            with video.open("rb") as file, previews.new_video(sha256) as target:
                start = file.read(12)
                if start[4:8] != b"ftyp":
                    log.warning("Video %s of the helper is not usable", sha256[:12])
                    continue
                with target.open("wb") as copy:
                    copy.write(start)
                    shutil.copyfileobj(file, copy, 1 << 20)
                if target.stat().st_size != size:
                    target.unlink()  # still being written
        except OSError as error:
            log.warning("Cannot take over a video: %s", error.strerror)


def convert_all(
    connection: sqlite3.Connection, config: Config, previews: PreviewStore, deadline: float | None
) -> None:
    """Make versions that browsers can play. Each night continues where the last one stopped."""
    folders = {area.id: area.path for area in config.areas}
    rows = connection.execute(
        "SELECT sha256, area, path FROM file WHERE playable = 0 GROUP BY sha256 ORDER BY path"
    ).fetchall()
    waiting = [row for row in rows if not previews.has_video(row["sha256"])]
    progress.step("videos", len(waiting))
    for index, row in enumerate(waiting):
        progress.done(index)
        left = deadline - time.monotonic() if deadline is not None else _LONGEST_CONVERSION
        if left <= 0:
            log.info("%s videos still have to be converted", len(waiting) - index)
            return
        if shutil.disk_usage(config.library_dir).free < _FREE_SPACE:
            log.warning("Not enough space to convert %s videos", len(waiting) - index)
            return
        folder = folders.get(row["area"])
        if folder is None or not (source := folder / row["path"]).is_file():
            continue
        limit = min(left, _LONGEST_CONVERSION)
        with previews.new_video(row["sha256"]) as target:
            try:
                _convert(source, target, limit)
                log.info("Converted %s", source)
            except subprocess.TimeoutExpired:
                if limit < _LONGEST_CONVERSION:
                    target.unlink(missing_ok=True)
                    log.info("%s videos still have to be converted", len(waiting) - index)
                    return
                log.warning("Giving up on %s: too slow", source)
                target.write_bytes(b"")
            except subprocess.CalledProcessError as error:
                if not source.is_file():
                    target.unlink(missing_ok=True)
                    continue  # the storage is gone, not the video damaged
                # An empty file keeps the next nights from trying again.
                log.warning("Cannot convert %s: %s", source, _last_line(error.stderr))
                target.write_bytes(b"")


def _convert(source: Path, target: Path, timeout: float) -> None:
    _ffmpeg(
        _input(source),
        [
            *("-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1"),
            "-vf",
            "yadif=deint=interlaced,"
            f"{_FIT}:force_original_aspect_ratio=decrease:force_divisible_by=2,format=yuv420p",
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "23"),
            *("-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-f", "mp4", str(target)),
        ],
        timeout,
    )


def tags(path: Path, timeout: float) -> list[tuple[str, str, str]]:
    """Everything the file says about itself, except how it is stored"""
    try:
        found = _probe(path, timeout)
        parts = [("Datei", found["format"])]
        parts += [
            (str(stream.get("codec_type", "")).capitalize(), stream) for stream in found["streams"]
        ]
        return [
            (section, str(name), str(value))
            for section, part in parts
            for name, value in {
                "codec": part.get("codec_long_name"),
                "frame_rate": _frame_rate(part.get("avg_frame_rate")),
                "bit_rate": part.get("bit_rate"),
                **part.get("tags", {}),
            }.items()
            if value
        ]
    except (subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return []


def duration(path: Path, timeout: float) -> float | None:
    """In seconds, or None if nobody can tell"""
    try:
        return _duration(_probe(path, timeout)["format"].get("duration"))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def _frame_rate(value: Any) -> str | None:
    top, _, bottom = str(value).partition("/")
    try:
        return f"{float(top) / float(bottom or 1):.4g}" if float(top) else None
    except (ValueError, ZeroDivisionError):
        return None


def _input(path: Path) -> list[str]:
    return [*_SAFE_INPUT, "-i", f"file:{path}"]


def _ffmpeg(before: list[str], after: list[str], timeout: float) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *before, *after]
    subprocess.run(command, check=True, capture_output=True, timeout=timeout)  # noqa: S603


def _probe(path: Path, timeout: float) -> Any:
    answer = subprocess.run(  # noqa: S603
        ["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", *_input(path)],  # noqa: S607
        check=True,
        capture_output=True,
        timeout=timeout,
    )
    return json.loads(answer.stdout)


def _read(details: Any) -> Facts:
    kinds: dict[str, str] = {}
    for stream in details["streams"]:
        kinds.setdefault(str(stream.get("codec_type")), str(stream.get("codec_name")))
    container = details["format"]
    tags = {key.lower(): value for key, value in container.get("tags", {}).items()}
    facts = Facts(duration=_duration(container.get("duration")))
    facts.playable = (
        "mp4" in container["format_name"]
        and kinds.get("video") in _BROWSER_VIDEO
        and kinds.get("audio", "aac") in _BROWSER_AUDIO
    )
    # Apple writes the local time here. The general field below is in UTC.
    if taken := _date(tags.get("com.apple.quicktime.creationdate"), local=True):
        facts.claims["taken_at", "video"] = taken
    if taken := _date(tags.get("creation_time"), local=False):
        facts.claims["taken_at", "container"] = taken
    make = clean_text(tags.get("com.apple.quicktime.make"))
    if model := clean_text(tags.get("com.apple.quicktime.model")):
        facts.claims["camera", "video"] = f"{make} {model}" if make else model
    position = tags.get("com.apple.quicktime.location.iso6709") or tags.get("location")
    if match := _POSITION.match(str(position or "")):
        latitude, longitude = float(match[1]), float(match[2])
        if (latitude, longitude) != (0, 0) and abs(latitude) <= 90 and abs(longitude) <= 180:
            facts.latitude, facts.longitude = latitude, longitude
            facts.claims["position", "gps"] = f"{latitude:.6f},{longitude:.6f}"
    return facts


def _date(value: Any, *, local: bool) -> str | None:
    try:
        moment = datetime.fromisoformat(str(value))
        if moment.year < 1990:  # cameras without a clock write 1904 or 1970
            return None
        if not local:
            moment = moment.astimezone()
    except (ValueError, OverflowError, OSError):
        return None
    return moment.replace(tzinfo=None, microsecond=0).isoformat()


def _duration(value: Any) -> float | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return round(seconds, 1) if 0 < seconds < 1_000_000 else None


def _last_line(output: bytes) -> str:
    lines = output.decode("utf-8", "replace").strip().splitlines()
    return lines[-1][:300] if lines else "unknown reason"
