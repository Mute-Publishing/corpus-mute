#!/usr/bin/env python3
"""
make_commons_upload.py
----------------------
Prepares the Wikimedia Commons upload of the 51 cover scans. It NEVER uploads anything and needs no
credentials. It writes output/commons_upload.csv, one row per cover, which upload_to_commons.py uploads.

Inputs
  output/cover_images.csv        file names, size, sha1, licence, categories, authors (make_cover_images_csv.py)
  output/issues_normalized.csv   issue title and publication date

Columns of output/commons_upload.csv
  local_id, local_file, commons_file_name, size_bytes, megapixels, sha1,
  wikitext          full file description page (Information template, licence, categories)
  caption           English caption (structured data, plain text): the description plus the issue ISSN token
                    (P9 in the Corpus Mute wiki)
  structured_data   JSON list of Wikibase statements for the file: licence, copyright status, creators, date, depicts
  upload_comment    edit summary for the upload
  corpus_item       Q id of the issue in the Corpus Mute wiki (used in the source line)
  warnings          problems found by the checks, "|" separated (empty = none)

Checks (always local; "--check" adds read-only requests to the Commons API)
  - file name has no characters Commons rejects, is unique, and is not too long
  - the issue has an ISSN token and the caption fits the 250 characters Commons allows
  - file exists on disk and its size/sha1 match cover_images.csv
  - with --check: the file name is not taken on Commons, the same bytes (sha1) are not on Commons yet
    (a cover uploaded earlier, same name and bytes, is fine), and the categories and the author user page exist

Standard library only.

Usage
  python mute-er-model/etl/make_commons_upload.py            # local checks only
  python mute-er-model/etl/make_commons_upload.py --check    # also query Commons (read-only)
  python mute-er-model/etl/make_commons_upload.py --show MI004   # print one description page
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
COVERS_DIR = REPO / "images" / "mute-covers"
COVERS_CSV = ROOT / "output" / "cover_images.csv"
ISSUES_CSV = ROOT / "output" / "issues_normalized.csv"
OUTPUT_CSV = ROOT / "output" / "commons_upload.csv"

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "corpus-mute-commons-prep/0.1 (https://corpus.metamute.org; read-only checks)"
CORPUS_ITEM_URL = "https://corpus.metamute.org/wiki/Item:{qid}"
# The issue items were created in inventory order starting at Q4 (MI001 = Q4), checked on both wikis.
FIRST_ISSUE_QID = 4

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
CAPTION_MAX = 250
# Wikidata items used in the structured data.
CC_BY_SA_4, COPYRIGHTED, MUTE_MAGAZINE = "Q18199165", "Q50423863", "Q6943763"
NAME_TAKEN = "file name already exists on Commons"
BAD_NAME_CHARS = re.compile(r'[#<>\[\]|{}:/\\?*"]')
FIELDS = ["local_id", "local_file", "commons_file_name", "size_bytes", "megapixels", "sha1",
          "wikitext", "caption", "structured_data", "upload_comment", "corpus_item", "warnings"]


def pretty_date(iso: str) -> str:
    """'1995-09' -> 'September 1995'; '1995' -> '1995'."""
    parts = iso.split("-")
    if len(parts) >= 2 and parts[1].isdigit() and 1 <= int(parts[1]) <= 12:
        return f"{MONTHS[int(parts[1]) - 1]} {parts[0]}"
    return parts[0]


def author_wikitext(names: list[str], urls: list[str]) -> str:
    """Credit line: Commons users become [[User:...]] links, other authors stay plain text."""
    out = []
    for name, url in zip(names, urls):
        m = re.match(r"https://commons\.wikimedia\.org/wiki/User:(.+)$", url or "")
        out.append(f"[[User:{urllib.parse.unquote(m[1])}|{name}]]" if m else name)
    return ", ".join(out)


def build_description(row: dict, issue: dict) -> str:
    title = issue["issue_title"].strip()
    what = f'Vol {issue["volume"]}, No. {issue["number"]}' + (f', "{title}"' if title else "")
    return f"Cover of ''Mute'' magazine, {what} ({pretty_date(row['date'])})."


def build_caption(row: dict, issue: dict) -> str:
    """The description without wiki markup, followed by the issue ISSN token."""
    return f"{build_description(row, issue).replace(chr(39) * 2, '')} {issue['issn_issue_token'].strip()}"


def snak(prop: str, kind: str, value) -> dict:
    return {"snaktype": "value", "property": prop, "datavalue": {"type": kind, "value": value}}


def statement(mainsnak: dict, qualifiers: list[dict] | None = None) -> dict:
    out = {"type": "statement", "rank": "normal", "mainsnak": mainsnak}
    if qualifiers:
        out["qualifiers"] = {q["property"]: [q] for q in qualifiers}
    return out


def build_structured_data(row: dict) -> list[dict]:
    """Licence, copyright status, creators, date and depicts, modelled as on other Commons files."""
    def item(prop: str, qid: str) -> dict:
        return snak(prop, "wikibase-entityid", {"entity-type": "item", "id": qid})

    creators = []
    for name, url in zip(row["author"].split("|"), row["author_urls"].split("|")):
        m = re.match(r"https://commons\.wikimedia\.org/wiki/User:(.+)$", url)
        if m:  # a Commons user without a Wikidata item: "unknown value" plus name, account and page
            creators.append(statement({"snaktype": "somevalue", "property": "P170"}, [
                snak("P2093", "string", name), snak("P4174", "string", urllib.parse.unquote(m[1])),
                snak("P2699", "string", url)]))
        elif name == "Mute magazine":
            creators.append(statement(item("P170", MUTE_MAGAZINE)))
        else:
            raise ValueError(f"no structured data rule for author {name!r}")
    year, month = (row["date"].split("-") + ["00"])[:2]
    date = {"time": f"+{year}-{month}-00T00:00:00Z", "timezone": 0, "before": 0, "after": 0,
            "precision": 9 if month == "00" else 10,  # 9 = year, 10 = month
            "calendarmodel": "http://www.wikidata.org/entity/Q1985727"}
    return [statement(item("P275", CC_BY_SA_4)), statement(item("P6216", COPYRIGHTED)), *creators,
            statement(snak("P571", "time", date)), statement(item("P180", MUTE_MAGAZINE))]


def build_wikitext(row: dict, issue: dict, qid: str) -> str:
    names, urls = row["author"].split("|"), row["author_urls"].split("|")
    description = build_description(row, issue)
    credit = ", ".join(names)  # attribution string required by the licence
    categories = [c for c in row["commons_categories"].split("|") if c != "CC-BY-SA-4.0"]
    # Category:CC-BY-SA-4.0 is added by the licence template, so it is not repeated.
    lines = [
        "=={{int:filedesc}}==",
        "{{Information",
        f"|description={{{{en|1={description}}}}}",
        f"|date={row['date']}",
        f"|source=[{row['source']} Mute website, issue page]; "
        f"[{CORPUS_ITEM_URL.format(qid=qid)} Corpus Mute catalogue record]",
        f"|author={author_wikitext(names, urls)}",
        "|permission=",
        "|other versions=",
        "}}",
        "",
        "=={{int:license-header}}==",
        f"{{{{self|cc-by-sa-4.0|attribution={credit}}}}}",
        "",
    ]
    lines += [f"[[Category:{c}]]" for c in categories]
    return "\n".join(lines) + "\n"


def api_get(params: dict) -> dict:
    url = COMMONS_API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def commons_checks(rows: list[dict], warnings: dict[str, list[str]]) -> None:
    """Read-only queries: taken file names, duplicate content, categories, author page."""
    titles = {f"File:{r['commons_file_name']}": r["local_id"] for r in rows}
    keys = list(titles)
    for i in range(0, len(keys), 40):
        data = api_get({"action": "query", "titles": "|".join(keys[i:i + 40])})
        for page in data["query"]["pages"]:
            if not page.get("missing") and not page.get("invalid"):
                warnings[titles[page["title"]]].append(NAME_TAKEN)
    for r in rows:
        data = api_get({"action": "query", "list": "allimages", "aisha1": r["sha1"], "ailimit": "5"})
        found = [img["title"] for img in data["query"]["allimages"]]
        own = f"File:{r['commons_file_name']}"
        if own in found:  # same name and same content: this cover has been uploaded
            found.remove(own)
            warnings[r["local_id"]].remove(NAME_TAKEN)
            print(f"{r['local_id']} is already uploaded")
        if found:
            warnings[r["local_id"]].append("same file content already on Commons: " + ", ".join(found))
        time.sleep(0.3)
    others = sorted({f"Category:{c}" for r in rows for c in r["commons_categories"].split("|")}
                    | {"User:Mrchristian"})
    data = api_get({"action": "query", "titles": "|".join(others)})
    for page in data["query"]["pages"]:
        if page.get("missing"):
            for r in rows:
                warnings[r["local_id"]].append(f"{page['title']} does not exist on Commons")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="also run read-only checks against Commons")
    ap.add_argument("--show", metavar="MI000", help="print the description page for one issue and exit")
    args = ap.parse_args()

    with open(COVERS_CSV, newline="", encoding="utf-8") as f:
        covers = list(csv.DictReader(f))
    with open(ISSUES_CSV, newline="", encoding="utf-8-sig") as f:
        issues = {f"MI{int(r['source_inventory_number']):03d}": r for r in csv.DictReader(f)}

    out_rows, warnings = [], {}
    names_seen: dict[str, str] = {}
    for c in covers:
        lid = c["local_id"]
        warnings[lid] = []
        name = c["commons_file_name"]
        if BAD_NAME_CHARS.search(name):
            warnings[lid].append("file name has characters Commons rejects")
        if len(name.encode("utf-8")) > 240:
            warnings[lid].append("file name longer than 240 bytes")
        if name.lower() in names_seen:
            warnings[lid].append(f"file name also used by {names_seen[name.lower()]}")
        names_seen[name.lower()] = lid
        path = COVERS_DIR / c["file_name"]
        if not path.is_file():
            warnings[lid].append("local file missing")
        elif path.stat().st_size != int(c["size_bytes"]):
            warnings[lid].append("local file size differs from cover_images.csv")
        if c["license"] != "CC-BY-SA-4.0":
            warnings[lid].append("licence is not CC-BY-SA-4.0")
        if not issues[lid]["issn_issue_token"].strip():
            warnings[lid].append("no ISSN token for the caption")
        if len(build_caption(c, issues[lid])) > CAPTION_MAX:
            warnings[lid].append(f"caption longer than {CAPTION_MAX} characters")
        if not c["author"]:
            warnings[lid].append("no author")

    if args.show:
        c = next((c for c in covers if c["local_id"] == args.show), None)
        if c is None:
            print(f"unknown {args.show}")
            return 2
        qid = f"Q{FIRST_ISSUE_QID + int(args.show[2:]) - 1}"
        print(f"Caption (en): {build_caption(c, issues[args.show])}\n")
        print(build_wikitext(c, issues[args.show], qid))
        return 0

    if args.check:
        commons_checks(covers, warnings)
        # Re-hashing the files on disk reads about 700 MB, so it is only done together with --check.
        for c in covers:
            path = COVERS_DIR / c["file_name"]
            if path.is_file():
                h = hashlib.sha1()
                with open(path, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                if h.hexdigest() != c["sha1"]:
                    warnings[c["local_id"]].append("local file sha1 differs from cover_images.csv")

    for c in covers:
        lid = c["local_id"]
        n = int(lid[2:])
        qid = f"Q{FIRST_ISSUE_QID + n - 1}"
        issue = issues[lid]
        what = f"Vol {issue['volume']}, No. {issue['number']}"
        out_rows.append({
            "local_id": lid,
            "local_file": f"images/mute-covers/{c['file_name']}",
            "commons_file_name": c["commons_file_name"],
            "size_bytes": c["size_bytes"],
            "megapixels": f"{int(c['width']) * int(c['height']) / 1e6:.1f}",
            "sha1": c["sha1"],
            "wikitext": build_wikitext(c, issue, qid),
            "caption": build_caption(c, issue),
            "structured_data": json.dumps(build_structured_data(c), separators=(",", ":")),
            "upload_comment": f"Cover of Mute magazine, {what}, CC BY-SA 4.0",
            "corpus_item": qid,
            "warnings": "|".join(warnings[lid]),
        })

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out_rows)

    total = sum(int(r["size_bytes"]) for r in out_rows)
    big = max(out_rows, key=lambda r: float(r["megapixels"]))
    print(f"Wrote {OUTPUT_CSV}  ({len(out_rows)} files, {total / 1e6:.0f} MB)")
    print(f"largest: {big['commons_file_name']} {big['megapixels']} MP, {int(big['size_bytes']) / 1e6:.1f} MB")
    bad = [r for r in out_rows if r["warnings"]]
    for r in bad:
        print(f"WARNING {r['local_id']}: {r['warnings']}")
    print("Commons checks:", "done" if args.check else "not run (use --check)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
