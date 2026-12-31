#!/usr/bin/env python3
"""
exhibition_data.py - read and check xml/mute-exhibitions.xml.

Shared by upload_exhibitions.py, build_linked_art.py and build_nanopub.py, so that Wikibase,
Linked Art and the nanopublications always come from the same records. Standard library only,
because the Wikibase loader runs with the plain python3 of WSL or a server.

  python exhibitions/scripts/exhibition_data.py     check the file (also against the DTD if lxml is installed)
"""

from __future__ import annotations

import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

EXHIBITIONS = Path(__file__).resolve().parent.parent
REPO = EXHIBITIONS.parent
XML_PATH = EXHIBITIONS / "xml" / "mute-exhibitions.xml"
MODEL_PATH = EXHIBITIONS / "model" / "exhibition-model.json"
ISSUES_PATH = REPO / "mute-er-model" / "xml" / "mute-issues.xml"
WIKIDATA_ITEMS_PATH = REPO / "mute-er-model" / "output" / "wikidata_items.csv"
COMMONS_PATH = REPO / "mute-er-model" / "output" / "commons_upload.csv"

MODEL = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
CLASSES = {c["key"]: c for c in MODEL["classes"]}
PROPS = {p["key"]: p for p in MODEL["properties"]}

# Classes a statement may point to.
RANGES = {
    "instance_of": {"object_type"}, "location": {"place"}, "organizer": {"organization", "person"},
    "creator": {"organization", "person"}, "produced_by": {"production"}, "exhibited_at": {"exhibition"},
}
PATTERNS = {
    "wikidata_item": r"Q[1-9]\d*", "aat_id": r"300\d{6}", "orcid_id": r"(\d{4}-){3}\d{3}[\dX]",
    "official_website": r"https?://\S+",
}
WORK_DESCRIPTIONS = {
    "exemplar_of": "Physical copy of the magazine issue, shown at the Slade School of Fine Art from 2026",
    "reproduces_cover_of": "Print of the magazine cover, shown at the Slade School of Fine Art in 2026",
}
MAX_TEXT = 250  # Wikibase limit for labels and descriptions


@dataclass
class Stmt:
    prop: str
    value: str
    kind: str = "text"  # text | ref (record in this file) | issue (Mute issue)
    lang: str = ""
    src: list[str] = field(default_factory=list)


@dataclass
class Record:
    id: str
    cls: str
    label: str
    description: str
    stmts: list[Stmt]
    provenance_note: str = ""

    def all(self, prop: str) -> list[Stmt]:
        return [s for s in self.stmts if s.prop == prop]

    def values(self, prop: str) -> list[str]:
        return [s.value for s in self.all(prop)]

    def one(self, prop: str) -> str | None:
        return next(iter(self.values(prop)), None)


@dataclass
class Source:
    text: str
    url: str


@dataclass
class Data:
    records: dict[str, Record]
    sources: dict[str, Source]
    issues: dict[str, dict]  # local ID -> label, wikidata, corpus_item, commons_file, url


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def load_issues() -> dict[str, dict]:
    with open(WIKIDATA_ITEMS_PATH, newline="", encoding="utf-8") as fh:
        wikidata = {r["local_id"]: r["wikidata_qid"] for r in csv.DictReader(fh)}
    with open(COMMONS_PATH, newline="", encoding="utf-8") as fh:
        commons = {r["local_id"]: r for r in csv.DictReader(fh)}
    return {
        i.get("id"): {
            "label": clean(i.findtext("label")),
            "url": clean(i.findtext("source_url")),
            "wikidata": wikidata[i.get("id")],
            "corpus_item": commons[i.get("id")]["corpus_item"],
            "commons_file": commons[i.get("id")]["commons_file_name"],
        }
        for i in ET.parse(ISSUES_PATH).getroot().findall("issue")
    }


def load() -> Data:
    root = ET.parse(XML_PATH).getroot()
    issues = load_issues()
    sources = {s.get("id"): Source(clean(s.text), s.get("url", "")) for s in root.find("sources")}
    records: dict[str, Record] = {}
    for group in root:
        if group.tag == "sources":
            continue
        for el in group:
            stmts = []
            for child in el:
                if child.tag in ("label", "description", "provenance_note"):
                    continue
                src = child.get("src", "").split()
                if child.get("ref"):
                    stmts.append(Stmt(child.tag, child.get("ref"), "ref", src=src))
                elif child.get("issue"):
                    stmts.append(Stmt(child.tag, child.get("issue"), "issue", src=src))
                else:
                    stmts.append(Stmt(child.tag, clean(child.text), lang=child.get("lang", ""), src=src))
            if el.tag == "title":
                raise ValueError("unexpected element")
            records[el.get("id")] = Record(el.get("id"), el.tag, clean(el.findtext("label")),
                                           clean(el.findtext("description")), stmts,
                                           clean(el.findtext("provenance_note")))
    for rec in records.values():
        if rec.cls == "work":
            link = next(s for s in rec.stmts if s.kind == "issue")
            issue, kind = issues.get(link.value), records.get(rec.one("instance_of") or "")
            rec.label = f"{issue['label'] if issue else link.value} ({kind.label if kind else '?'})"
            rec.description = WORK_DESCRIPTIONS[link.prop]
    return Data(records, sources, issues)


def valid_date(value: str) -> bool:
    try:
        date.fromisoformat(value if len(value) == 10 else f"{value}-01")
        return bool(re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", value))
    except ValueError:
        return False


def check(data: Data) -> list[str]:
    problems = []
    for rec in data.records.values():
        def bad(text: str) -> None:
            problems.append(f"{rec.id}: {text}")

        if rec.cls not in CLASSES:
            bad(f"class '{rec.cls}' is not in the model")
        for what, text in (("label", rec.label), ("description", rec.description)):
            if not text or len(text) > MAX_TEXT:
                bad(f"{what} is empty or longer than {MAX_TEXT} characters")
        for s in rec.stmts:
            if s.prop not in PROPS:
                bad(f"property '{s.prop}' is not in the model")
                continue
            if s.kind == "issue" and s.value not in data.issues:
                bad(f"{s.prop} points to '{s.value}', which is not a Mute issue")
            if s.kind == "ref":
                target = data.records.get(s.value)
                allowed = {rec.cls} if s.prop == "part_of" else RANGES[s.prop]
                if target is None or target.cls not in allowed:
                    bad(f"{s.prop} points to '{s.value}', expected a record of class {sorted(allowed)}")
                elif s.value == rec.id:
                    bad(f"{s.prop} points to itself")
            if s.prop in PATTERNS and not re.fullmatch(PATTERNS[s.prop], s.value):
                bad(f"{s.prop} '{s.value}' has the wrong format")
            if PROPS[s.prop]["datatype"] == "time" and not valid_date(s.value):
                bad(f"{s.prop} '{s.value}' is not a date (YYYY-MM or YYYY-MM-DD)")
            for src in s.src:
                if src not in data.sources:
                    bad(f"{s.prop} cites '{src}', which is not a source")
        start, end = rec.one("start_date"), rec.one("end_date")
        if start and end and end < start[:len(end)]:
            bad("the end date is before the start date")
    # The same issue must not be recorded twice for one display.
    seen = Counter((ex, s.prop, s.value) for r in data.records.values() if r.cls == "work"
                   for s in r.stmts if s.kind == "issue" for ex in r.values("exhibited_at"))
    problems += [f"{ex}: issue {issue} is listed {n} times ({prop})" for (ex, prop, issue), n in seen.items() if n > 1]
    return problems


def main() -> int:
    try:
        from lxml import etree
        etree.parse(str(XML_PATH), etree.XMLParser(dtd_validation=True, load_dtd=True))
        print("DTD valid.")
    except ImportError:
        print("lxml is not installed: DTD not checked.")
    data = load()
    problems = check(data)
    if problems:
        print(f"{len(problems)} problem(s):", *problems, sep="\n  ")
        return 1
    print("Records:", ", ".join(f"{n} {cls}" for cls, n in Counter(r.cls for r in data.records.values()).items()))
    for rec in data.records.values():
        if rec.cls == "exhibition":
            shown = sum(rec.id in r.values("exhibited_at") for r in data.records.values())
            print(f"  {rec.id} {rec.label}: {shown} objects")
    return 0


if __name__ == "__main__":
    sys.exit(main())
