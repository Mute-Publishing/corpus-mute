#!/usr/bin/env python3
"""
make_cover_images_csv.py
------------------------
Builds output/cover_images.csv: one row per issue cover file in images/mute-covers/
(the folder is gitignored, this CSV is the tracked record of what is in it).

Each file is named after the issue label, "Mute Vol {v}, No. {n}[ - {title}].jpg", and is
matched to its issue by (volume, number) against output/issues_normalized.csv.

Columns
  local_id, issue_label, file_name      key, label, file name on disk = file name on the wiki
  commons_file_name                     name to use on Wikimedia Commons (same as file_name until
                                        the Commons upload is signed off)
  mime_type, width, height, size_bytes, sha1   technical data read from the file
  license, license_url                  CC-BY-SA-4.0
  commons_categories                    "|" separated, no "Category:" prefix
  date, source, author, author_urls     Commons Information template data. author and author_urls are
                                        "|" separated and aligned (blank URL = no page)
  qa_needs_author_check                 "no" once the author/credit line is confirmed

Standard library only.

Usage
  python mute-er-model/etl/make_cover_images_csv.py
"""

from __future__ import annotations

import csv
import hashlib
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
COVERS_DIR = REPO / "images" / "mute-covers"
ISSUES_CSV = ROOT / "output" / "issues_normalized.csv"
OUTPUT_CSV = ROOT / "output" / "cover_images.csv"

LICENSE = "CC-BY-SA-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
# Wikimedia Commons categories (without the "Category:" prefix). The licence category
# is also added by the licence template on Commons; it is listed so the data is complete.
COMMONS_CATEGORIES = ["Mute (magazine) covers", "Mute (magazine)", "CC-BY-SA-4.0"]
# (name, URL) in credit order. Mrchristian is the Commons user who uploads the files.
AUTHORS = [
    ("Mrchristian", "https://commons.wikimedia.org/wiki/User:Mrchristian"),
    ("Mute magazine", ""),
]

FIELDS = [
    "local_id", "issue_label", "file_name", "commons_file_name", "mime_type",
    "width", "height", "size_bytes", "sha1", "license", "license_url",
    "commons_categories", "date", "source", "author", "author_urls", "qa_needs_author_check",
]

NAME_RE = re.compile(r"^Mute Vol (\d+), No\. (\d+)(?: - .*)?\.jpe?g$", re.I)


def jpeg_size(path: Path) -> tuple[int, int]:
    """Return (width, height) from the first SOFn marker of a JPEG file."""
    with open(path, "rb") as f:
        if f.read(2) != b"\xff\xd8":
            raise ValueError(f"{path.name}: not a JPEG")
        while True:
            b = f.read(1)
            while b and b != b"\xff":
                b = f.read(1)
            while b == b"\xff":
                b = f.read(1)
            if not b:
                raise ValueError(f"{path.name}: no SOF marker")
            marker = b[0]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                continue  # markers without a length
            (length,) = struct.unpack(">H", f.read(2))
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                _precision, height, width = struct.unpack(">BHH", f.read(5))
                return width, height
            f.seek(length - 2, 1)


def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    with open(ISSUES_CSV, newline="", encoding="utf-8-sig") as f:
        issues = list(csv.DictReader(f))
    by_key = {}
    for r in issues:
        by_key[(int(r["volume"]), int(r["number"]))] = r

    rows, problems = [], []
    for path in sorted(COVERS_DIR.iterdir()):
        if not path.is_file():
            continue
        m = NAME_RE.match(path.name)
        if not m:
            problems.append(f"unrecognised file name: {path.name}")
            continue
        issue = by_key.get((int(m[1]), int(m[2])))
        if issue is None:
            problems.append(f"no issue for: {path.name}")
            continue
        width, height = jpeg_size(path)
        inv = int(issue["source_inventory_number"])
        title = issue["issue_title"].strip()
        base = f"Mute Vol {issue['volume']}, No. {issue['number']}"
        rows.append({
            "local_id": f"MI{inv:03d}",
            "issue_label": f"{base} - {title}" if title else base,
            "file_name": path.name,
            "commons_file_name": path.name,
            "mime_type": "image/jpeg",
            "width": width,
            "height": height,
            "size_bytes": path.stat().st_size,
            "sha1": sha1_of(path),
            "license": LICENSE,
            "license_url": LICENSE_URL,
            "commons_categories": "|".join(COMMONS_CATEGORIES),
            "date": issue["publication_date_iso"],
            "source": issue["source_url_html"],
            "author": "|".join(n for n, _u in AUTHORS),
            "author_urls": "|".join(u for _n, u in AUTHORS),
            "qa_needs_author_check": "no",
        })

    seen = [r["local_id"] for r in rows]
    missing = sorted({f"MI{int(r['source_inventory_number']):03d}" for r in issues} - set(seen))
    dupes = sorted({x for x in seen if seen.count(x) > 1})
    if missing:
        problems.append(f"issues without a cover: {', '.join(missing)}")
    if dupes:
        problems.append(f"issues with more than one cover file: {', '.join(dupes)}")

    rows.sort(key=lambda r: r["local_id"])
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    print(f"Wrote {OUTPUT_CSV}  ({len(rows)} covers)")
    biggest = max(rows, key=lambda r: r["width"] * r["height"])
    print(f"largest: {biggest['file_name']} {biggest['width']}x{biggest['height']} "
          f"({biggest['width'] * biggest['height'] / 1e6:.1f} MP)")
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
