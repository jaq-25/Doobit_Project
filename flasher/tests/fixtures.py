"""Builds fake-but-structurally-valid merged ESP32-S3 images for tests. Never shipped as firmware."""
from __future__ import annotations

import random
import struct

APP_OFFSET = 0x10000


def _header(chip_id: int) -> bytes:
    # magic, segments, spi mode, speed/size, entry addr, wp pin, spi drv x3, chip id, min rev ...
    return struct.pack("<BBBBIBBBBHBHxxxxxxxxx", 0xE9, 2, 2, 0x4F, 0x40375000, 0xEE, 0, 0, 0, chip_id, 0, 0)


def _partition(ptype: int, subtype: int, offset: int, size: int, label: bytes) -> bytes:
    return b"\xaa\x50" + struct.pack("<BBII", ptype, subtype, offset, size) + label.ljust(16, b"\0") + b"\0\0\0\0"


def make_merged_image(seed: int = 1, chip_id: int = 0x0009, partition_table: bool = True,
                      app_present: bool = True, total: int = 0x20000) -> bytes:
    rng = random.Random(seed)
    image = bytearray(b"\xff" * total)
    image[0:len(_header(chip_id))] = _header(chip_id)
    image[0x20:0x1000] = bytes(rng.randrange(256) for _ in range(0x1000 - 0x20))  # "bootloader"
    if partition_table:
        table = (_partition(1, 2, 0x9000, 0x5000, b"nvs")
                 + _partition(1, 1, 0xE000, 0x2000, b"otadata")
                 + _partition(0, 0x10, APP_OFFSET, 0x140000, b"app0")
                 + b"\xeb\xeb" + b"\xff" * 30)
        image[0x8000:0x8000 + len(table)] = table
    if app_present:
        app = _header(chip_id) + bytes(rng.randrange(256) for _ in range(total - APP_OFFSET - 24))
        image[APP_OFFSET:APP_OFFSET + len(app)] = app[: total - APP_OFFSET]
    return bytes(image)
