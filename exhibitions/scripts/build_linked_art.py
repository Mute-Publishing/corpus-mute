#!/usr/bin/env python3
"""
build_linked_art.py - export xml/mute-exhibitions.xml as Linked Art JSON-LD (https://linked.art/).

Writes one file per record to exhibitions/linked-art/<folder>/<id>.json. Nothing is written unless
every record is valid against the official Linked Art 1.0 JSON schemas, every link between records
points to a record that exists, and every statement was exported. Also writes index.json, the list
of records for the viewer page exhibitions/linked-art/index.html (which is edited by hand).

Adapted from data-models/portability/build_linked_art.py of the Linked Open Exhibition project
(https://github.com/NFDI4Culture/linked-open-exhibition, MIT License). Changes: reads the Mute XML,
exports umbrella exhibitions, and links copies and prints to the magazine issues.

  pip install -r exhibitions/requirements.txt
  python exhibitions/scripts/build_linked_art.py [--base https://example.org/linked-art/]
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import sys
import urllib.request
from pathlib import Path
from urllib.parse import quote

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from exhibition_data import EXHIBITIONS, REPO, Data, Record, check, load

OUT = EXHIBITIONS / "linked-art"
SCHEMA_CACHE = Path(os.getenv("LINKED_ART_SCHEMA_DIR", str(EXHIBITIONS / ".cache" / "linked-art-schema")))
SCHEMA_URL = "https://linked.art/api/1.0/schema/"
CONTEXT = "https://linked.art/ns/v1/linked-art.json"
# Permanent addresses. w3id.org redirects them to the files on GitHub Pages, see docs/exhibition-linked-data.md.
DEFAULT_BASE = "https://w3id.org/corpus-mute/linked-art/"

AAT = "http://vocab.getty.edu/aat/"
WIKIDATA = "http://www.wikidata.org/entity/"
CORPUS_ITEM = "https://corpus.metamute.org/wiki/Item:"
COMMONS_FILE = "https://commons.wikimedia.org/wiki/Special:FilePath/"

# class -> (folder and schema name, Linked Art class)
TARGET = {
    "work": ("object", "HumanMadeObject"),
    "person": ("person", "Person"),
    "organization": ("group", "Group"),
    "place": ("place", "Place"),
    "object_type": ("concept", "Type"),
    "exhibition": ("event", "Activity"),
}
FOLDERS = ["concept", "event", "group", "image", "object", "person", "place", "set", "text"]


class ExportError(Exception):
    pass


def aat(number: str, label: str, meta: dict | None = None) -> dict:
    concept = {"id": AAT + number, "type": "Type", "_label": label}
    if meta:
        concept["classified_as"] = [meta]
    return concept


PRIMARY_NAME = aat("300404670", "Primary Name")
SYSTEM_NUMBER = aat("300435704", "System-Assigned Number")
ORCID = {"id": WIKIDATA + "Q51044", "type": "Type", "_label": "ORCID"}
TYPE_OF_WORK = aat("300435443", "Type of Work")
NOTE = aat("300027200", "Note", aat("300418049", "Brief Text"))
EXHIBITING = aat("300054766", "Exhibiting")
EXHIBITION_COLLECTION = aat("300378926", "Exhibition Collection")
PERIODICAL = aat("300026657", "Periodicals")
DIGITAL_IMAGE = aat("300215302", "Digital Image")
WEB_PAGE = aat("300264578", "Web Page")
ENGLISH = {"id": AAT + "300388277", "type": "Language", "_label": "English"}


def name(content: str) -> dict:
    return {"type": "Name", "classified_as": [PRIMARY_NAME], "content": content, "language": [ENGLISH]}


def identifier(content: str, kind: dict = SYSTEM_NUMBER) -> dict:
    return {"type": "Identifier", "classified_as": [kind], "content": content}


def web_page(url: str, label: str) -> dict:
    return {"type": "LinguisticObject", "_label": label, "digitally_carried_by": [
        {"type": "DigitalObject", "classified_as": [WEB_PAGE], "access_point": [{"id": url, "type": "DigitalObject"}]}]}


def bounds(value: str) -> tuple[str, str]:
    """First and last second of YYYY-MM or YYYY-MM-DD."""
    if len(value) == 7:
        year, month = map(int, value.split("-"))
        first, last = f"{value}-01", f"{value}-{calendar.monthrange(year, month)[1]:02d}"
    else:
        first = last = value
    return f"{first}T00:00:00Z", f"{last}T23:59:59Z"


class Exporter:
    def __init__(self, data: Data, base: str = DEFAULT_BASE):
        self.data = data
        self.base = base.rstrip("/") + "/"
        self.records: dict[tuple[str, str], dict] = {}
        self.used: set[tuple[str, int]] = set()  # statements that were exported
        self.shown = {v for r in data.records.values() for v in r.values("exhibited_at")}

    def take(self, rec: Record, prop: str) -> list[str]:
        found = [(n, s.value) for n, s in enumerate(rec.stmts) if s.prop == prop]
        self.used |= {(rec.id, n) for n, _ in found}
        return [value for _, value in found]

    def uri(self, folder: str, local_id: str) -> str:
        return f"{self.base}{folder}/{local_id}"

    def ref(self, local_id: str) -> dict:
        rec = self.data.records[local_id]
        folder, la_class = TARGET[rec.cls]
        return {"id": self.uri(folder, local_id), "type": la_class, "_label": rec.label}

    def set_ref(self, exhibition_id: str) -> dict:
        return {"id": self.uri("set", f"{exhibition_id}-objects"), "type": "Set",
                "_label": f"Objects in {self.data.records[exhibition_id].label}"}

    def issue_ref(self, issue: str) -> dict:
        return {"id": self.uri("text", issue), "type": "LinguisticObject", "_label": self.data.issues[issue]["label"]}

    def cover_ref(self, issue: str) -> dict:
        return {"id": self.uri("image", f"{issue}-cover"), "type": "VisualItem",
                "_label": f"Cover of {self.data.issues[issue]['label']}"}

    def add(self, folder: str, local_id: str, la_class: str, label: str, body: dict) -> None:
        record = {"@context": CONTEXT, "id": self.uri(folder, local_id), "type": la_class, "_label": label}
        record.update({k: v for k, v in body.items() if v})
        self.records[(folder, local_id)] = record

    def common(self, rec: Record, la_class: str) -> dict:
        titles = self.take(rec, "title") or [rec.label]
        ids = [identifier(rec.id)] + [identifier(v, ORCID) for v in self.take(rec, "orcid_id")]
        same = [WIKIDATA + v for v in self.take(rec, "wikidata_item")] + [AAT + v for v in self.take(rec, "aat_id")]
        return {
            "identified_by": [name(t) for t in titles] + ids,
            "equivalent": [{"id": u, "type": la_class} for u in same],
            "referred_to_by": [{"type": "LinguisticObject", "classified_as": [NOTE], "content": v} for v in self.take(rec, "note")],
        }

    def timespan(self, rec: Record) -> dict | None:
        single, start, end = (next(iter(self.take(rec, p)), None) for p in ("inception", "start_date", "end_date"))
        span = {"type": "TimeSpan"}
        if single or start:
            span["begin_of_the_begin"] = bounds(single or start)[0]
        if single or end:
            span["end_of_the_end"] = bounds(single or end)[1]
        return span if len(span) > 1 else None

    def production(self, local_id: str) -> dict:
        """Linked Art has no separate records for productions, so each object repeats its production."""
        rec = self.data.records[local_id]
        out = {"type": "Production", "_label": rec.label, "identified_by": [identifier(rec.id)],
               "timespan": self.timespan(rec), "carried_out_by": [self.ref(v) for v in self.take(rec, "creator")]}
        return {k: v for k, v in out.items() if v}

    def work(self, rec: Record) -> None:
        body = self.common(rec, "HumanMadeObject")
        made = self.take(rec, "produced_by")
        copies, prints = self.take(rec, "exemplar_of"), self.take(rec, "reproduces_cover_of")
        for issue in copies + prints:
            self.issue(issue)
        body.update({
            "classified_as": [{**self.ref(v), "classified_as": [TYPE_OF_WORK]} for v in self.take(rec, "instance_of")],
            "produced_by": self.production(made[0]) if made else None,
            "carries": [self.issue_ref(v) for v in copies],
            "shows": [self.cover_ref(v) for v in copies + prints],
            "member_of": [self.set_ref(v) for v in self.take(rec, "exhibited_at")],
        })
        self.add("object", rec.id, "HumanMadeObject", rec.label, body)

    def issue(self, local_id: str) -> None:
        """The magazine issue as a publication, and its cover. Both are described in full in Corpus Mute."""
        issue = self.data.issues[local_id]
        cover = self.cover_ref(local_id)
        self.add("text", local_id, "LinguisticObject", issue["label"], {
            "classified_as": [PERIODICAL],
            "identified_by": [name(issue["label"]), identifier(local_id)],
            "equivalent": [{"id": WIKIDATA + issue["wikidata"], "type": "LinguisticObject"}],
            "subject_of": [web_page(CORPUS_ITEM + issue["corpus_item"], "Corpus Mute catalogue record"),
                           web_page(issue["url"], "Issue page on metamute.org")],
            "representation": [{"type": "VisualItem", "_label": cover["_label"], "digitally_shown_by": [
                {"type": "DigitalObject", "classified_as": [DIGITAL_IMAGE], "access_point": [
                    {"id": COMMONS_FILE + quote(issue["commons_file"]), "type": "DigitalObject"}]}]}],
        })
        self.add("image", f"{local_id}-cover", "VisualItem", cover["_label"], {
            "identified_by": [name(cover["_label"])],
            "represents": [self.issue_ref(local_id)],
        })

    def exhibition(self, rec: Record) -> None:
        body = self.common(rec, "Activity")
        parent = self.take(rec, "part_of")
        body.update({
            "classified_as": [EXHIBITING],
            "timespan": self.timespan(rec),
            "took_place_at": [self.ref(v) for v in self.take(rec, "location")],
            "carried_out_by": [self.ref(v) for v in self.take(rec, "organizer")],
            "subject_of": [web_page(v, "Official website") for v in self.take(rec, "official_website")],
            "part_of": self.ref(parent[0]) if parent else None,
            "used_specific_object": [self.set_ref(rec.id)] if rec.id in self.shown else [],
        })
        self.add("event", rec.id, "Activity", rec.label, body)
        if rec.id in self.shown:
            ref = self.set_ref(rec.id)
            self.add("set", f"{rec.id}-objects", "Set", ref["_label"],
                     {"classified_as": [EXHIBITION_COLLECTION], "identified_by": [name(ref["_label"])]})

    def simple(self, rec: Record) -> None:
        folder, la_class = TARGET[rec.cls]
        body = self.common(rec, la_class)
        parent = [self.ref(v) for v in self.take(rec, "part_of")]
        body["member_of" if rec.cls == "organization" else "part_of"] = parent
        self.add(folder, rec.id, la_class, rec.label, body)

    def run(self) -> dict[tuple[str, str], dict]:
        for rec in self.data.records.values():
            if rec.cls == "work":
                self.work(rec)
            elif rec.cls == "exhibition":
                self.exhibition(rec)
            elif rec.cls != "production":  # written into the objects
                self.simple(rec)
        left = sorted({f"{r.id}: {s.prop}" for r in self.data.records.values() for n, s in enumerate(r.stmts)
                       if (r.id, n) not in self.used})
        if left:
            raise ExportError("no Linked Art export for:\n  " + "\n  ".join(left))
        return self.records


def load_schema(schema_name: str) -> dict:
    path = SCHEMA_CACHE / f"{schema_name}.json"
    if not path.exists():
        request = urllib.request.Request(f"{SCHEMA_URL}{schema_name}.json", headers={"User-Agent": "corpus-mute/0.1"})
        with urllib.request.urlopen(request, timeout=60) as response:
            content = response.read()
        json.loads(content)
        SCHEMA_CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return json.loads(path.read_text(encoding="utf-8"))


def validate(records: dict[tuple[str, str], dict], base: str) -> list[str]:
    schemas = {n: load_schema(n) for n in [*FOLDERS, "core"]}
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
    validators = {f: Draft202012Validator(schemas[f], registry=registry, format_checker=FormatChecker()) for f in FOLDERS}
    known = {r["id"] for r in records.values()}
    problems = []

    def links(node):
        if isinstance(node, dict):
            if str(node.get("id", "")).startswith(base):
                yield node["id"]
            for value in node.values():
                yield from links(value)
        elif isinstance(node, list):
            for value in node:
                yield from links(value)

    for (folder, local_id), record in records.items():
        problems += [f"{folder}/{local_id}: {e.json_path}: {e.message[:300]}" for e in validators[folder].iter_errors(record)]
        problems += [f"{folder}/{local_id}: link to missing record {u}" for u in links(record) if u not in known]
    return problems


def viewer_index(records: dict[tuple[str, str], dict], base: str) -> dict:
    """What the viewer needs to list records and to follow links backwards."""
    def key(node: dict) -> str:
        return node["id"].removeprefix(base)

    images = {f"text/{local_id}": r["representation"][0]["digitally_shown_by"][0]["access_point"][0]["id"]
              for (folder, local_id), r in records.items() if folder == "text"}
    out = {}
    for (folder, local_id), r in records.items():
        entry = {"label": r["_label"]}
        if folder == "event" and "part_of" in r:
            entry["part_of"] = key(r["part_of"])
        if folder == "object":
            entry["member_of"] = [key(s) for s in r["member_of"]]
            entry["issue"] = "text/" + key(r["shows"][0]).removeprefix("image/").removesuffix("-cover")
        issue = {"object": entry.get("issue"), "text": f"text/{local_id}"}.get(folder)
        if issue:
            entry["image"] = images[issue]
        out[f"{folder}/{local_id}"] = entry
    return {"base": base, "records": dict(sorted(out.items()))}


def write(records: dict[tuple[str, str], dict], base: str) -> None:
    for folder in FOLDERS:
        wanted = {f"{local_id}.json" for f, local_id in records if f == folder}
        for old in (OUT / folder).glob("*.json"):
            if old.name not in wanted:
                old.unlink()
        if wanted:
            (OUT / folder).mkdir(parents=True, exist_ok=True)
    for (folder, local_id), record in records.items():
        text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
        (OUT / folder / f"{local_id}.json").write_text(text, encoding="utf-8", newline="\n")
    text = json.dumps(viewer_index(records, base), indent=1, ensure_ascii=False) + "\n"
    (OUT / "index.json").write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the Mute exhibition records as Linked Art JSON-LD")
    parser.add_argument("--base", default=DEFAULT_BASE, help=f"start of all record URIs (default: {DEFAULT_BASE})")
    args = parser.parse_args()

    data = load()
    problems = check(data)
    if not problems:
        try:
            exporter = Exporter(data, args.base)
            records = exporter.run()
            problems = validate(records, exporter.base)
        except ExportError as e:
            problems = [str(e)]
    if problems:
        print(f"{len(problems)} problem(s), nothing written:", *problems[:50], sep="\n  ")
        return 1
    write(records, exporter.base)
    counts = {f: sum(folder == f for folder, _ in records) for f in FOLDERS}
    print(f"{len(records)} Linked Art records valid and written to {OUT.relative_to(REPO)}: "
          + ", ".join(f"{n} {f}" for f, n in counts.items() if n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
