#!/usr/bin/env python3
"""
upload_to_wikidata.py
---------------------
Creates or completes one Wikidata item per Mute issue, from xml/mute-issues.xml and output/cover_images.csv.

Without --upload it only prints what it would do. With --upload it logs in with the same bot password as
upload_to_commons.py (grants "Edit existing pages" and "Create, edit, and move pages").

output/wikidata_items.csv records the Wikidata item of every issue. It is written after each new item, so a
run can be repeated without creating duplicates. Keep it in git. Issues listed there are completed: missing
statements and the alias are added, statements with other values are reported and left alone. The only
values replaced are those in REPLACE.

Not uploaded, on purpose: the ISSN (it belongs to the magazine item), ISBNs that are invalid or used by two
issues (docs/isbn-issues.md), and season names that are not titles.

Standard library only.

Usage
  python mute-er-model/etl/upload_to_wikidata.py --only MI002,MI042,MI045            # dry run
  python mute-er-model/etl/upload_to_wikidata.py --only MI002,MI042,MI045 --upload --summary "..."   # up to 9 issues
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import urllib.error
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from make_commons_upload import CORPUS_ITEM_URL, FIRST_ISSUE_QID, pretty_date, snak, statement
from upload_to_commons import Commons, UploadError, compare_statements, credentials, statement_key

ROOT = Path(__file__).resolve().parent.parent
XML_PATH = ROOT / "xml" / "mute-issues.xml"
COVERS_CSV = ROOT / "output" / "cover_images.csv"
ITEMS_CSV = ROOT / "output" / "wikidata_items.csv"

API = "https://www.wikidata.org/w/api.php"
GRANTS = {"item-term": "Edit existing pages", "createpage": "Create, edit, and move pages"}
ISSUE, MUTE_MAGAZINE, MUTE_PUBLISHING, ENGLISH = "Q28869365", "Q6943763", "Q115486583", "Q1860"
CORPUS_MUTE = "Q142959222"  # the catalogue that the ISSN tokens belong to
# Date on which all issue pages were checked to state volume, number, title, date, ISBN and token.
RETRIEVED = "2026-12-24"
# Small batches that are checked one at a time. Edits do not wait when Wikidata is lagged (no maxlag), so keep it small.
MAX_BATCH = 9
SUMMARY = "Mute magazine issue from the Corpus Mute catalogue, https://corpus.metamute.org"
# (issue, property): existing values to replace. MI001 had another cover image; MI010 was "published in" London.
REPLACE = {("MI001", "P18"), ("MI010", "P1433")}
SEASON = re.compile(r"^\((Winter|Spring|Summer|Autumn)\b.*\)$")


def item(prop: str, qid: str) -> dict:
    return snak(prop, "wikibase-entityid", {"entity-type": "item", "id": qid})


def text(prop: str, value: str) -> dict:
    return snak(prop, "string", value)


def date(prop: str, iso: str) -> dict:
    year, month, day = (iso.split("-") + ["00", "00"])[:3]
    return snak(prop, "time", {
        "time": f"+{year}-{month}-{day}T00:00:00Z", "timezone": 0, "before": 0, "after": 0,
        "precision": 9 if month == "00" else 10 if day == "00" else 11,  # year, month, day
        "calendarmodel": "http://www.wikidata.org/entity/Q1985727"})


def hyphenated_isbn(isbn: str) -> str:
    """Wikidata wants hyphens. Mute has used two publisher prefixes."""
    for prefix in (("978", "1", "906496"), ("978", "0", "9550664"), ("978", "0", "9554796")):
        start = "".join(prefix)
        if isbn.startswith(start):
            return "-".join([*prefix, isbn[len(start):-1], isbn[-1]])
    raise UploadError(f"unknown publisher prefix in ISBN {isbn}")


def load_issues() -> list[dict]:
    with open(COVERS_CSV, newline="", encoding="utf-8") as f:
        covers = {r["local_id"]: r["commons_file_name"] for r in csv.DictReader(f)}
    issues = [{c.tag: (c.text or "").strip() for c in i} for i in ET.parse(XML_PATH).getroot().findall("issue")]
    isbns = Counter(d["isbn13"] for d in issues if d.get("isbn13"))
    for d in issues:
        d["cover_file"] = covers[d["local_id"]]
        if isbns.get(d.get("isbn13"), 0) > 1:
            d["isbn13"] = ""
    return issues


def build_statements(d: dict) -> list[dict]:
    reference = [{"snaks": {"P854": [text("P854", d["source_url"])], "P813": [date("P813", RETRIEVED)]},
                  "snaks-order": ["P854", "P813"]}]

    def sourced(mainsnak: dict, qualifiers: list[dict] | None = None) -> dict:
        return {**statement(mainsnak, qualifiers), "references": reference}

    corpus_url = CORPUS_ITEM_URL.format(qid=f"Q{FIRST_ISSUE_QID + int(d['local_id'][2:]) - 1}")
    out = [statement(item("P31", ISSUE)),
           sourced(item("P1433", MUTE_MAGAZINE)),
           sourced(text("P478", d["volume"])),
           sourced(text("P433", d["number"])),
           sourced(date("P577", d["publication_date"]))]
    if d.get("title") and not SEASON.match(d["title"]):
        out.append(sourced(snak("P1476", "monolingualtext", {"text": d["title"], "language": "en"})))
    out += [statement(item("P407", ENGLISH)),
            statement(item("P123", MUTE_PUBLISHING)),
            statement(text("P18", d["cover_file"])),
            statement(text("P973", d["source_url"]), [item("P407", ENGLISH)]),
            statement(text("P973", corpus_url), [item("P407", ENGLISH)]),
            sourced(text("P528", d["issn_issue_token"]), [item("P972", CORPUS_MUTE), item("P2378", MUTE_PUBLISHING)])]
    if d.get("isbn13"):
        out.append(sourced(text("P212", hyphenated_isbn(d["isbn13"]))))
    return out


def terms(d: dict) -> tuple[str, str, str]:
    """(label, description, alias)"""
    return d["label"], f"issue of Mute magazine, {pretty_date(d['publication_date'])}", d["issn_issue_token"]


def read_items() -> dict[str, str]:
    with open(ITEMS_CSV, newline="", encoding="utf-8") as f:
        return {r["local_id"]: r["wikidata_qid"] for r in csv.DictReader(f)}


def write_items(items: dict[str, str]) -> None:
    with open(ITEMS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["local_id", "wikidata_qid"])
        w.writerows(sorted(items.items()))


def get_entity(site: Commons, qid: str) -> dict:
    for _ in range(4):
        entity = site.get(action="wbgetentities", ids=qid,
                          props="info|labels|descriptions|aliases|claims")["entities"][qid]
        if "missing" not in entity:
            break
        time.sleep(5)  # a new item can take a moment to appear
    if "missing" in entity or "redirects" in entity:
        raise UploadError(f"{qid} was deleted or merged, correct {ITEMS_CSV.name}")
    return entity


def find_existing(site: Commons, d: dict) -> list[str]:
    """Items that already carry this label or token, to avoid creating a duplicate."""
    label, _description, token = terms(d)
    found = {}
    for words in (label, token):
        for hit in site.get(action="wbsearchentities", search=words, language="en", type="item", limit=20)["search"]:
            if hit.get("match", {}).get("text", "").lower() == words.lower():
                found[hit["id"]] = True
    return list(found)


def edit(site: Commons, summary: str, data: dict, **target) -> dict:
    return site.post(action="wbeditentity", data=json.dumps(data), summary=summary, token=site.token,
                     **target, **{"assert": "user"})["entity"]


def show(claims: list[dict]) -> str:
    out = []
    for c in claims:
        value = statement_key(c)[1]
        out.append(f"      {c['mainsnak']['property']:5} {value[0][1:8] if isinstance(value, tuple) else value}")
    return "\n".join(out)


def plan_changes(local_id: str, planned: list[dict], entity: dict) -> tuple[list[dict], list[str], list[str]]:
    """(claims to send, properties replaced, properties left alone)"""
    missing, other = compare_statements(planned, entity["claims"])
    replaced = [p for p in other if (local_id, p) in REPLACE]
    for prop in replaced:
        old = entity["claims"][prop]
        if len(old) != 1:
            raise UploadError(f"{entity['id']} has {len(old)} values for {prop}, expected 1")
        new = next(c for c in planned if c["mainsnak"]["property"] == prop)
        missing.append({**new, "id": old[0]["id"]})
    return missing, replaced, [p for p in other if p not in replaced]


def run(only: str, do_upload: bool, summary: str) -> None:
    issues = {d["local_id"]: d for d in load_issues()}
    ids = list(dict.fromkeys(i.strip() for i in only.split(",") if i.strip()))
    unknown = [i for i in ids if i not in issues]
    if unknown or not ids:
        raise UploadError(f"unknown issue id: {', '.join(unknown) or '(none given)'}")
    if do_upload and len(ids) > MAX_BATCH:
        raise UploadError(f"{len(ids)} issues given, upload at most {MAX_BATCH} at a time")
    items = read_items()
    site = Commons(API, GRANTS)
    if do_upload:
        print(f"Writing {len(ids)} issue(s) to Wikidata. Edit summary: {summary}")
        site.login(*credentials())

    for local_id in ids:
        d = issues[local_id]
        label, description, alias = terms(d)
        planned = build_statements(d)
        qid = items.get(local_id)
        print(f"\n{local_id}  {label}")

        if not qid:
            existing = find_existing(site, d)
            if existing:
                raise UploadError(f"{local_id} may already exist as {', '.join(existing)}. If so, add it to "
                                  f"{ITEMS_CSV.name}, then run again")
            if not do_upload:
                print(f"  [dry run] would create: {description} | alias {alias}\n{show(planned)}")
                continue
            qid = edit(site, summary, {
                "labels": {"en": {"language": "en", "value": label}},
                "descriptions": {"en": {"language": "en", "value": description}},
                "aliases": {"en": [{"language": "en", "value": alias}]},
                "claims": planned}, new="item")["id"]
            items[local_id] = qid
            write_items(items)
            print("  created")

        entity = get_entity(site, qid)
        claims, replaced, left_alone = plan_changes(local_id, planned, entity)
        has_alias = alias in [a["value"] for a in entity.get("aliases", {}).get("en", [])]
        if claims or not has_alias:
            print(f"  {'adding' if do_upload else '[dry run] would add'}: {'' if has_alias else f'alias {alias}'}"
                  + (f" (replacing {', '.join(replaced)})" if replaced else "") + f"\n{show(claims)}")
            if do_upload:
                data = {"claims": claims}
                if not has_alias:
                    data["aliases"] = [{"language": "en", "value": alias, "add": ""}]
                edit(site, summary, data, id=qid,
                     baserevid=entity["lastrevid"])
                entity = get_entity(site, qid)
                claims, _replaced, left_alone = plan_changes(local_id, planned, entity)
                if claims or alias not in [a["value"] for a in entity["aliases"].get("en", [])]:
                    raise UploadError(f"{qid} could not be verified, check it on Wikidata")
        else:
            print("  complete")
        if left_alone:
            print(f"  NOTE: other values on Wikidata, left alone: {', '.join(left_alone)}")
        print(f"  https://www.wikidata.org/wiki/{qid}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", required=True, metavar="MI002,MI042", help="issue ids, comma separated")
    ap.add_argument("--upload", action="store_true", help="really write to Wikidata (default: dry run)")
    ap.add_argument("--summary", default=SUMMARY, help="edit summary shown in the Wikidata history")
    args = ap.parse_args()
    try:
        run(args.only, args.upload, args.summary)
    except (UploadError, urllib.error.URLError, TimeoutError) as e:
        print(f"STOPPED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
