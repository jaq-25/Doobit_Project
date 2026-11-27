"""Firmware catalogue: what the site offers, and proof that each file is what it claims.

The catalogue is ``firmware/catalog.json`` plus the ``.bin`` files next to it. Nothing here
talks to the network. ``tools/add_firmware.py`` is the only thing that writes to it.

Every image offered to a user must be a *merged* ESP32-S3 image (bootloader + partition table +
app in one file, written at flash offset 0x0). The Arduino IDE does not produce one; README Part 2
builds it with ``esptool merge-bin``. We check that on load, because flashing the wrong file (an
app-only .bin, an ESP32-C3 image) would leave a non-technical user with a board that does not boot
and no idea why.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

CHIP_FAMILY = "ESP32-S3"          # the name ESP Web Tools expects in the manifest
CHIP_ID_ESP32S3 = 0x0009          # esp_chip_id_t value stored in every image header
IMAGE_MAGIC = 0xE9
PARTITION_TABLE_OFFSET = 0x8000   # fixed by the ESP-IDF bootloader
PARTITION_ENTRY_SIZE = 32
PARTITION_MAGIC = b"\xaa\x50"
PARTITION_TYPE_APP = 0x00
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MIN_IMAGE_BYTES = PARTITION_TABLE_OFFSET + PARTITION_ENTRY_SIZE

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.bin$")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,23}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SCHEMA = 1
CATALOG_NAME = "catalog.json"


@dataclass(frozen=True)
class Firmware:
    id: str            # URL-safe slug, also the league for now ("afl", "nba")
    label: str         # shown on the button: "AFL"
    description: str   # one line under the label
    version: str
    file: str          # file name inside the firmware directory
    sha256: str
    size: int
    released: str      # YYYY-MM-DD

    @property
    def name(self) -> str:
        return self.label


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_merged_image(data: bytes) -> list[str]:
    """Return a list of problems with ``data`` as a merged ESP32-S3 image (empty = looks right)."""
    problems: list[str] = []
    if len(data) < MIN_IMAGE_BYTES:
        return [f"only {len(data)} bytes: too small to be a complete (merged) image"]
    if len(data) > MAX_IMAGE_BYTES:
        problems.append(f"{len(data)} bytes is larger than the 16 MB flash chip")

    if data[0] != IMAGE_MAGIC:
        problems.append("does not start with an ESP image header (0xE9)")
    else:
        chip_id = struct.unpack_from("<H", data, 12)[0]
        if chip_id != CHIP_ID_ESP32S3:
            problems.append(f"built for chip id 0x{chip_id:04x}, not the ESP32-S3 (0x0009)")

    if data[PARTITION_TABLE_OFFSET:PARTITION_TABLE_OFFSET + 2] != PARTITION_MAGIC:
        problems.append("no partition table at 0x8000: this is an app-only file, "
                        "merge the pieces with esptool merge-bin first (see README, Part 2)")
        return problems

    app_offset = _first_app_offset(data)
    if app_offset is None:
        problems.append("the partition table lists no app partition")
    elif app_offset + 16 > len(data):
        problems.append(f"the app should start at 0x{app_offset:x} but the file ends before that")
    elif data[app_offset] != IMAGE_MAGIC:
        problems.append(f"no app image at 0x{app_offset:x}: bootloader and partitions are there, "
                        "but the app is missing")
    return problems


def _first_app_offset(data: bytes) -> int | None:
    pos = PARTITION_TABLE_OFFSET
    end = PARTITION_TABLE_OFFSET + 0x1000
    while pos + PARTITION_ENTRY_SIZE <= min(end, len(data)):
        if data[pos:pos + 2] != PARTITION_MAGIC:
            return None  # MD5 entry (0xEB 0xEB) or blank flash: end of the table
        ptype = data[pos + 2]
        offset = struct.unpack_from("<I", data, pos + 4)[0]
        if ptype == PARTITION_TYPE_APP:
            return offset
        pos += PARTITION_ENTRY_SIZE
    return None


def _check_entry(raw: object) -> tuple[Firmware | None, list[str]]:
    """Validate the *shape* of one catalogue entry (not the file it points to)."""
    if not isinstance(raw, dict):
        return None, ["entry is not an object"]
    problems: list[str] = []

    def text(key: str, pattern: re.Pattern | None = None, maxlen: int = 120) -> str:
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"'{key}' is missing")
            return ""
        if len(value) > maxlen or (pattern is not None and not pattern.match(value)):
            problems.append(f"'{key}' has an invalid value")
            return ""
        return value

    fw_id = text("id", ID_RE)
    label = text("label", maxlen=40)
    description = text("description", maxlen=160)
    version = text("version", VERSION_RE)
    file = text("file", FILE_RE)
    sha = text("sha256", SHA256_RE)
    released = text("released", DATE_RE)
    size = raw.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        problems.append("'size' is missing")
        size = 0
    if problems:
        return None, problems
    return Firmware(fw_id, label, description, version, file, sha, size, released), []


def load_catalog(directory: str | os.PathLike) -> tuple[list[Firmware], list[str]]:
    """Read the catalogue and verify every file. Returns (usable entries, problems).

    A bad entry is left out and reported; it never takes the whole site down, and it is never
    offered to a user.
    """
    directory = Path(directory)
    path = directory / CATALOG_NAME
    if not path.is_file():
        return [], [f"{CATALOG_NAME} not found in {directory}"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"{CATALOG_NAME} cannot be read: {exc}"]
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("firmware"), list):
        return [], [f"{CATALOG_NAME} is not a schema-{SCHEMA} catalogue"]
    if doc.get("chip") != CHIP_FAMILY:
        return [], [f"{CATALOG_NAME} is for chip '{doc.get('chip')}', this site only serves {CHIP_FAMILY}"]

    usable: list[Firmware] = []
    problems: list[str] = []
    seen_ids: set[str] = set()
    for index, raw in enumerate(doc["firmware"]):
        fw, shape_problems = _check_entry(raw)
        where = f"entry {index + 1}" + (f" ({raw.get('id')})" if isinstance(raw, dict) and raw.get("id") else "")
        if fw is None:
            problems.extend(f"{where}: {p}" for p in shape_problems)
            continue
        if fw.id in seen_ids:
            problems.append(f"{where}: duplicate id")
            continue
        seen_ids.add(fw.id)

        file_path = directory / fw.file
        try:
            data = file_path.read_bytes()
        except OSError:
            problems.append(f"{where}: file {fw.file} is missing")
            continue
        if len(data) != fw.size:
            problems.append(f"{where}: {fw.file} is {len(data)} bytes, the catalogue says {fw.size}")
            continue
        if sha256_of(data) != fw.sha256:
            problems.append(f"{where}: {fw.file} does not match its recorded SHA-256 (changed or corrupted)")
            continue
        image_problems = validate_merged_image(data)
        if image_problems:
            problems.extend(f"{where}: {p}" for p in image_problems)
            continue
        usable.append(fw)
    return usable, problems


def save_catalog(directory: str | os.PathLike, entries: list[Firmware]) -> None:
    """Write the catalogue atomically (a crash mid-write must not leave half a file)."""
    directory = Path(directory)
    doc = {"schema": SCHEMA, "chip": CHIP_FAMILY, "firmware": [asdict(e) for e in entries]}
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".catalog-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(doc, handle, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, directory / CATALOG_NAME)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def manifest_for(fw: Firmware, firmware_url_prefix: str = "/firmware") -> dict:
    """The ESP Web Tools manifest for one firmware.

    - One merged part at offset 0.
    - ``new_install_improv_wait_time: 0``: our firmware does not speak Improv Wi-Fi, so do not
      make the user wait ten seconds for a device that will never answer.
    - ``new_install_prompt_erase`` is left off: ESP Web Tools then wipes the whole flash on a
      fresh install, which is what we want (a clean board, no stale settings). The page tells
      users the Doobit will ask for Wi-Fi again.
    """
    return {
        "name": fw.name,
        "version": fw.version,
        "new_install_improv_wait_time": 0,
        "builds": [
            {
                "chipFamily": CHIP_FAMILY,
                "parts": [{"path": f"{firmware_url_prefix}/{fw.file}", "offset": 0}],
            }
        ],
    }
