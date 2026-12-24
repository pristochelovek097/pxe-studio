#!/usr/bin/env python3
"""Inject PXE Studio unattended-install files into a Linux Mint casper initrd.

Usage: build-mint-initrd.py <source-initrd.lz> <output-initrd.lz>

The Mint initrd is a concatenation of uncompressed cpio archives followed by a
zstd-compressed main cpio archive.  This script patches the main archive,
replaces scripts/casper-bottom/ORDER (appending our hook) and recompresses it.
Only stdlib + the zstd/zstd CLI are required.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTOINSTALL = ROOT / "autoinstall"


def parse_newc_record(data: bytes, off: int) -> tuple[dict, int]:
    if data[off:off + 6] not in (b"070701", b"070702"):
        raise ValueError(f"not a newc cpio header at offset {off}")
    hdr = data[off:off + 110]
    fields = {
        "ino": int(hdr[6:14], 16),
        "mode": int(hdr[14:22], 16),
        "uid": int(hdr[22:30], 16),
        "gid": int(hdr[30:38], 16),
        "nlink": int(hdr[38:46], 16),
        "mtime": int(hdr[46:54], 16),
        "filesize": int(hdr[54:62], 16),
        "devmajor": int(hdr[62:70], 16),
        "devminor": int(hdr[70:78], 16),
        "rdevmajor": int(hdr[78:86], 16),
        "rdevminor": int(hdr[86:94], 16),
        "namesize": int(hdr[94:102], 16),
        "check": int(hdr[102:110], 16),
    }
    name_raw = data[off + 110:off + 110 + fields["namesize"]]
    name = name_raw[:-1].decode("utf-8", errors="surrogateescape")
    p = off + 110 + fields["namesize"]
    p = (p + 3) & ~3
    payload = data[p:p + fields["filesize"]]
    p += fields["filesize"]
    p = (p + 3) & ~3
    return {"name": name, "raw": data[off:p], "payload": payload, **fields}, p


def make_newc_record(name: str, mode: int, payload: bytes, ino: int) -> bytes:
    name_raw = name.encode("utf-8") + b"\x00"
    hdr = "070701" + "".join(
        f"{value:08x}" for value in (
            ino, mode, 0, 0, 1, 0, len(payload), 0, 0, 0, 0, len(name_raw), 0,
        )
    )
    out = hdr.encode("ascii") + name_raw
    out += b"\x00" * ((-len(out)) % 4)
    out += payload
    out += b"\x00" * ((-len(payload)) % 4)
    return out


def parse_archive(data: bytes) -> tuple[list[dict], int]:
    records: list[dict] = []
    off = 0
    while off < len(data):
        rec, off = parse_newc_record(data, off)
        records.append(rec)
        if rec["name"] == "TRAILER!!!":
            return records, off
    raise ValueError("cpio archive has no TRAILER!!!")


def build(source: Path, output: Path) -> None:
    data = source.read_bytes()
    # Walk leading uncompressed cpio archives.
    off = 0
    while data[off:off + 6] in (b"070701", b"070702"):
        _, off = parse_newc_record(data, off)
        while off < len(data) and data[off] == 0:
            off += 1
        # Stop when the next byte is not another cpio header (e.g. zstd).
        if data[off:off + 6] not in (b"070701", b"070702"):
            break
    prefix = data[:off]
    if data[off:off + 4] != b"\x28\xb5\x2f\xfd":
        raise ValueError(f"expected zstd main initramfs at offset {off}")

    decompressed = subprocess.run(
        ["zstd", "-d", "-q", "-c"], input=data[off:], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=True,
    ).stdout
    records, trailer_end = parse_archive(decompressed)
    if trailer_end != len(decompressed):
        # Keep only the first archive (standard layout) but report oddity.
        print(f"warning: {len(decompressed) - trailer_end} trailing bytes ignored", file=sys.stderr)

    driver = (AUTOINSTALL / "mint-installer.py").read_bytes()
    hook = (AUTOINSTALL / "mint-hook.sh").read_bytes()
    old_order = b""
    for rec in records:
        if rec["name"] == "scripts/casper-bottom/ORDER":
            old_order = rec["payload"]
            break
    if not old_order:
        raise ValueError("scripts/casper-bottom/ORDER not found in initrd")
    new_order = old_order.rstrip(b"\n") + b"\n/scripts/casper-bottom/61pxe_mint_autoinstall \"$@\"\n"

    out_parts: list[bytes] = []
    ino = 0x100000
    for rec in records:
        if rec["name"] == "TRAILER!!!":
            continue
        if rec["name"] == "scripts/casper-bottom/ORDER":
            continue
        out_parts.append(rec["raw"])
    ino += 1
    out_parts.append(make_newc_record("scripts/casper-bottom/61pxe_mint_autoinstall", 0o100755, hook, ino))
    ino += 1
    out_parts.append(make_newc_record("scripts/casper-bottom/ORDER", 0o100644, new_order, ino))
    ino += 1
    out_parts.append(make_newc_record("opt/pxe-mint-autoinstall/mint-installer.py", 0o100755, driver, ino))
    out_parts.append(make_newc_record("TRAILER!!!", 0, b"", 0))
    new_cpio = b"".join(out_parts)

    compressed = subprocess.run(
        ["zstd", "-q", "-19", "-T0", "-c"], input=new_cpio, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=True,
    ).stdout
    output.write_bytes(prefix + compressed)
    print(f"wrote {output} ({output.stat().st_size} bytes), main cpio entries: {len(records) - 1}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"usage: {sys.argv[0]} <source-initrd.lz> <output-initrd.lz>", file=sys.stderr)
        sys.exit(2)
    build(Path(sys.argv[1]), Path(sys.argv[2]))
