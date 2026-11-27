from __future__ import annotations

import datetime as dt
import json
import math
import os
import shutil
import re
import subprocess
import time
from pathlib import PurePosixPath


HEIF_EXTENSIONS = {".heic", ".heif", ".avif"}


DATE_PATTERNS = [
    re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?:[T_ -]?(\d{2})(\d{2})(\d{2}))?(?!\d)"),
    re.compile(r"(?<!\d)(\d{4})[-._](\d{1,2})[-._](\d{1,2})(?!\d)(?:[T _.-](\d{2})[:._-](\d{2})[:._-](\d{2})(?!\d))?"),
    re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日(?:[ T_](\d{2}):(\d{2}):(\d{2})(?!\d))?"),
]


class MetadataError(ValueError):
    pass


class MetadataCancelled(Exception):
    pass


def named_date(name):
    matches = sorted((match for pattern in DATE_PATTERNS for match in pattern.finditer(name)),
                     key=lambda match: (match.start(), -len(match[0])))
    for match in matches:
        try:
            day = dt.date(*map(int, match.group(1, 2, 3)))
        except ValueError:
            continue
        if match[4] is not None:
            try:
                return dt.datetime(day.year, day.month, day.day, *map(int, match.group(4, 5, 6)))
            except ValueError:
                pass
        return day
    return None


def date_fields(value, source):
    return {
        "timeline_at": value.isoformat(),
        "photo_date": value.date().isoformat() if isinstance(value, dt.datetime) else value.isoformat(),
        "date_source": source,
        "date_precision": "second" if isinstance(value, dt.datetime) else "day",
        "captured_at": None,
    }


def fallback_metadata(relative, root_name, mtime):
    path = PurePosixPath(relative)
    value = named_date(path.stem)
    if value is not None:
        return date_fields(value, "filename")
    for name in [parent.name for parent in path.parents if parent.name] + [root_name]:
        value = named_date(name)
        if value is not None:
            return date_fields(value, "folder")
    return date_fields(dt.datetime.fromtimestamp(mtime / 1_000_000_000), "mtime")


def capture_date(tags):
    raw = str(tags.get("datetimeoriginal", "")).strip().rstrip("\0")
    match = re.fullmatch(r"(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?", raw)
    if not match:
        return None
    try:
        value = dt.datetime(*map(int, match.group(1, 2, 3, 4, 5, 6)))
    except ValueError:
        return None
    fraction = str(tags.get("subsectimeoriginal", match[7] or "")).strip()
    if fraction.isdigit():
        value = value.replace(microsecond=int(fraction[:6].ljust(6, "0")))
    offset = str(tags.get("offsettimeoriginal", tags.get("0x9011", ""))).strip()
    if re.fullmatch(r"[+-]\d{2}:\d{2}", offset):
        hours, minutes = map(int, offset[1:].split(":"))
        if hours < 24 and minutes < 60:
            delta = dt.timedelta(hours=hours, minutes=minutes) * (-1 if offset[0] == "-" else 1)
            value = value.replace(tzinfo=dt.timezone(delta))
    result = date_fields(value.replace(tzinfo=None), "exif")
    result["captured_at"] = value.isoformat()
    return result

def parse_probe(payload):
    frames = payload.get("frames", [])
    streams = payload.get("streams", [])
    frame = frames[0] if frames else {}
    stream = streams[0] if streams else {}
    groups = [group for group in payload.get("stream_groups", []) if group.get("type") == "Tile Grid" and group.get("components")]
    group = max(groups, key=lambda value: (bool(value.get("disposition", {}).get("default")),
                int(value["components"][0].get("width", 0)) * int(value["components"][0].get("height", 0)))) if groups else None
    if group and stream.get("disposition", {}).get("default") and not group.get("disposition", {}).get("default"):
        group = None
    primary = group["components"][0] if group else {**stream, **frame}
    width, height = int(primary.get("width", 0)), int(primary.get("height", 0))
    if not 0 < width <= 1_000_000 or not 0 < height <= 1_000_000:
        raise MetadataError("invalid_dimensions")
    tags = {}
    for section in (payload.get("format", {}), stream, frame, group or {}):
        for key, value in section.get("tags", {}).items():
            tags[key.rsplit("/", 1)[-1].lower()] = value
    rotation = 0
    for section in ((primary,) if group else (stream, frame)):
        for side in section.get("side_data_list", []):
            if "rotation" in side:
                try:
                    rotation = round(float(side["rotation"])) % 360
                except (ValueError, OverflowError):
                    pass
    if rotation % 180 == 90:
        width, height = height, width
    result = {"width": width, "height": height, "rotation": rotation}
    captured = capture_date(tags)
    if captured:
        result.update(captured)
    return result


def read_metadata(path, ffprobe, stop):
    if ffprobe is None:
        raise MetadataError("probe_unavailable")
    command = [
        str(ffprobe), "-v", "error", "-threads", "1", "-max_alloc", "134217728",
        "-protocol_whitelist", "file,pipe", "-select_streams", "v:0", "-read_intervals", "%+#1",
        "-show_entries", "frame=width,height:frame_tags:frame_side_data=rotation:"
        "stream=width,height:stream_disposition=default:stream_tags:stream_side_data=rotation:format_tags",
        "-of", "json", str(path),
    ]
    if path.suffix.lower() in HEIF_EXTENSIONS:
        entry = command.index("-show_entries") + 1
        command[entry] += ":stream_group=index,type:stream_group_disposition=default:stream_group_component=width,height:stream_group_side_data=rotation:subcomponent=:stream_group_stream="
        command.insert(-1, "-show_stream_groups")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    started = time.monotonic()
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=flags) as process:
        while True:
            try:
                output, _ = process.communicate(timeout=.2)
                break
            except subprocess.TimeoutExpired:
                if stop.is_set() or time.monotonic() - started >= 8:
                    process.kill()
                    process.communicate()
                    if stop.is_set():
                        raise MetadataCancelled()
                    raise MetadataError("probe_timeout")
        if stop.is_set():
            raise MetadataCancelled()
        if process.returncode:
            raise MetadataError("probe_failed")
    if len(output) > 2 * 1024 * 1024:
        raise MetadataError("metadata_too_large")
    try:
        return parse_probe(json.loads(output))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise MetadataError("invalid_metadata") from error


def parse_location(payload):
    if not isinstance(payload, list) or len(payload) != 1 or not isinstance(payload[0], dict):
        raise MetadataError('invalid_metadata')
    tags = payload[0]
    if 'Error' in tags:
        raise MetadataError('unreadable')
    if 'GPSLatitude' not in tags and 'GPSLongitude' not in tags:
        return None
    datum = re.sub(r'[^A-Z0-9]', '', str(tags.get('GPSMapDatum', 'WGS84')).upper())
    if datum not in ('WGS84', 'WGS1984'):
        raise MetadataError('unsupported_gps_datum')
    latitude, longitude = tags.get('GPSLatitude'), tags.get('GPSLongitude')
    for value, limit in [(latitude, 90), (longitude, 180)]:
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > limit:
            raise MetadataError('invalid_gps')
    return {'latitude': latitude, 'longitude': longitude}


def read_location(path, exiftool, stop):
    if not exiftool:
        raise MetadataError('exiftool_unavailable')
    command = [str(exiftool)]
    if os.name == 'nt' and exiftool.suffix.lower() != '.exe':
        perl = shutil.which('perl')
        if not perl:
            raise MetadataError('exiftool_unavailable')
        command.insert(0, perl)
    name = str(path.resolve())
    if any(character in name for character in '\r\n'):
        raise MetadataError('unsupported_filename')
    command += ['-config', '', '-j', '-n', '-GPSLatitude', '-GPSLongitude', '-GPSMapDatum', '-charset', 'filename=UTF8', '-@', '-']
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
    started = time.monotonic()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags) as process:
        argument = (name + '\n').encode('utf-8')
        while True:
            try:
                output, _ = process.communicate(input=argument, timeout=.2)
                break
            except subprocess.TimeoutExpired:
                argument = None
                if stop.is_set() or time.monotonic() - started >= 8:
                    process.kill(); process.communicate()
                    if stop.is_set():
                        raise MetadataCancelled()
                    raise MetadataError('location_timeout')
        if stop.is_set():
            raise MetadataCancelled()
        if process.returncode:
            raise MetadataError('location_failed')
    if len(output) > 2 * 1024 * 1024:
        raise MetadataError('metadata_too_large')
    try:
        return parse_location(json.loads(output))
    except (ValueError, TypeError) as error:
        if isinstance(error, MetadataError):
            raise
        raise MetadataError('invalid_metadata') from error
