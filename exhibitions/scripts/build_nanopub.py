#!/usr/bin/env python3
"""
build_nanopub.py - write one unsigned nanopublication (https://nanopub.net/) per exhibition.

Output: exhibitions/nanopub/<id>.trig, from the same records as build_linked_art.py.

Adapted from data-models/portability/build_nanopub.py of the Linked Open Exhibition project
(https://github.com/NFDI4Culture/linked-open-exhibition, MIT License). The files are drafts with a
temporary address.

  python exhibitions/scripts/build_nanopub.py                  build the unsigned drafts
  python exhibitions/scripts/build_nanopub.py --publish-test   build, sign, send to the TEST server;
                                                               signed copies go to exhibitions/nanopub/test/

Signing uses the key and profile in .nanopub in the home folder (made once with --setup of the Linked
Open Exhibition script). The private key (id_rsa) must never be shared or added to the repository.

There is no option for the real network on purpose: a published nanopublication cannot be changed,
and the Linked Art records it points to must be online first.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, FOAF, PROV, RDF, RDFS, XSD

from build_linked_art import Exporter, ExportError, validate
from exhibition_data import EXHIBITIONS, REPO, Data, Record, check, load

OUT = EXHIBITIONS / "nanopub"
CREATOR = URIRef("https://orcid.org/0000-0002-8579-9717")
CREATOR_NAME = "Simon Worthington"
LICENSE = URIRef("https://creativecommons.org/publicdomain/zero/1.0/")

CRM = Namespace("http://www.cidoc-crm.org/cidoc-crm/")
LA = Namespace("https://linked.art/ns/terms/")
NP = Namespace("http://www.nanopub.org/nschema#")
NPX = Namespace("http://purl.org/nanopub/x/")
# Temporary address, replaced by the permanent one (with a checksum of the content) when signing.
THIS = Namespace("http://purl.org/nanopub/temp/np/")
NANOPUB = URIRef(str(THIS))
GRAPHS = [THIS[n] for n in ("Head", "assertion", "provenance", "pubinfo")]

RDF_CLASS = {"Activity": CRM["E7_Activity"], "Person": CRM["E21_Person"], "Group": CRM["E74_Group"],
             "Place": CRM["E53_Place"], "Type": CRM["E55_Type"], "HumanMadeObject": CRM["E22_Human-Made_Object"],
             "LinguisticObject": CRM["E33_Linguistic_Object"], "VisualItem": CRM["E36_Visual_Item"]}
EXHIBITION_LINKS = {"classified_as": "P2_has_type", "took_place_at": "P7_took_place_at",
                    "carried_out_by": "P14_carried_out_by", "part_of": "P9i_forms_part_of"}
# Members of the Set are listed one by one. The title is the label; notes stay in the Linked Art record.
HANDLED = {*EXHIBITION_LINKS, "@context", "id", "type", "_label", "equivalent", "timespan", "subject_of",
           "used_specific_object", "identified_by", "referred_to_by"}


def as_list(value) -> list:
    return value if isinstance(value, list) else [value] if value else []


def add_timespan(g, subject: URIRef, node: URIRef, span: dict) -> None:
    g.add((subject, CRM["P4_has_time-span"], node))
    g.add((node, RDF.type, CRM["E52_Time-Span"]))
    for key, prop in (("begin_of_the_begin", "P82a_begin_of_the_begin"), ("end_of_the_end", "P82b_end_of_the_end")):
        if key in span:
            g.add((node, CRM[prop], Literal(span[key], datatype=XSD.dateTime)))


def add_assertion(g, record: dict, by_id: dict[str, dict]) -> None:
    unknown = set(record) - HANDLED
    if unknown:
        raise ExportError(f"no nanopublication export for {sorted(unknown)}")

    def describe(node: dict) -> URIRef:
        uri = URIRef(node["id"])
        g.add((uri, RDF.type, RDF_CLASS[node["type"]]))
        g.add((uri, RDFS.label, Literal(node["_label"])))
        for same in by_id.get(node["id"], {}).get("equivalent", []):
            g.add((uri, LA["equivalent"], URIRef(same["id"])))
        return uri

    def add_object(item: dict) -> URIRef:
        uri = describe(item)
        for kind in item["classified_as"]:
            g.add((uri, CRM["P2_has_type"], describe(kind)))
        for issue in item.get("carries", []):
            g.add((uri, CRM["P128_carries"], describe(issue)))
        if "carries" not in item:  # a print: the cover it shows, and the issue that cover belongs to
            for cover in item["shows"]:
                g.add((uri, CRM["P65_shows_visual_item"], describe(cover)))
                for issue in by_id[cover["id"]]["represents"]:
                    g.add((URIRef(cover["id"]), CRM["P138_represents"], describe(issue)))
        if made := item.get("produced_by"):
            local_id = made["identified_by"][0]["content"]
            production = THIS[local_id]
            g.add((production, RDF.type, CRM["E12_Production"]))
            g.add((production, RDFS.label, Literal(made["_label"])))
            g.add((production, CRM["P108_has_produced"], uri))
            for actor in made.get("carried_out_by", []):
                g.add((production, CRM["P14_carried_out_by"], describe(actor)))
            if "timespan" in made:
                add_timespan(g, production, THIS[f"{local_id}-timespan"], made["timespan"])
        return uri

    exhibition = describe(record)
    for key, prop in EXHIBITION_LINKS.items():
        for node in as_list(record.get(key)):
            g.add((exhibition, CRM[prop], describe(node)))
    for other in by_id.values():  # the displays of an umbrella exhibition
        if other["type"] == "Activity" and other.get("part_of", {}).get("id") == record["id"]:
            g.add((exhibition, CRM["P9_consists_of"], describe(other)))
    for text in record.get("subject_of", []):
        for carrier in text["digitally_carried_by"]:
            for page in carrier["access_point"]:
                uri = URIRef(page["id"])
                g.add((exhibition, CRM["P129i_is_subject_of"], uri))
                g.add((uri, RDF.type, CRM["E73_Information_Object"]))
                g.add((uri, RDFS.label, Literal(text["_label"])))
    for shown in record.get("used_specific_object", []):
        for item in by_id.values():
            if any(s["id"] == shown["id"] for s in item.get("member_of", [])):
                g.add((exhibition, CRM["P16_used_specific_object"], add_object(item)))
    if span := record.get("timespan"):
        add_timespan(g, exhibition, THIS["timespan"], span)


def source_urls(rec: Record, data: Data) -> list[str]:
    """Web sources of the exhibition and of the works shown in it."""
    stmts = list(rec.stmts)
    for work in data.records.values():
        stmts += [s for s in work.all("exhibited_at") if s.value == rec.id]
    return sorted({data.sources[x].url for s in stmts for x in s.src if data.sources[x].url})


def build(rec: Record, record: dict, by_id: dict[str, dict], data: Data, created: Literal) -> Dataset:
    ds = Dataset()
    for prefix, ns in (("this", THIS), ("np", NP), ("crm", CRM), ("la", LA), ("prov", PROV), ("dcterms", DCTERMS), ("foaf", FOAF)):
        ds.bind(prefix, ns)
    head, assertion, provenance, pubinfo = GRAPHS

    g = ds.graph(head)
    g.add((NANOPUB, RDF.type, NP["Nanopublication"]))
    g.add((NANOPUB, NP["hasAssertion"], assertion))
    g.add((NANOPUB, NP["hasProvenance"], provenance))
    g.add((NANOPUB, NP["hasPublicationInfo"], pubinfo))

    add_assertion(ds.graph(assertion), record, by_id)

    g = ds.graph(provenance)
    g.add((assertion, PROV["wasAttributedTo"], CREATOR))
    g.add((assertion, RDFS.comment, Literal(rec.provenance_note, lang="en")))
    for url in source_urls(rec, data):
        g.add((assertion, PROV["wasDerivedFrom"], URIRef(url)))

    g = ds.graph(pubinfo)
    g.add((NANOPUB, RDFS.label, Literal(f"Exhibition: {record['_label']}")))
    g.add((NANOPUB, DCTERMS["created"], created))
    g.add((NANOPUB, DCTERMS["creator"], CREATOR))
    g.add((NANOPUB, DCTERMS["license"], LICENSE))
    g.add((CREATOR, FOAF["name"], Literal(CREATOR_NAME)))
    return ds


def quads(ds: Dataset) -> set:
    return {(s, p, o, str(getattr(c, "identifier", c))) for s, p, o, c in ds.quads((None, None, None, None))}


def read(text: str) -> Dataset:
    ds = Dataset()
    ds.parse(data=text, format="trig")
    return ds


def write_unsigned(rec: Record, record: dict, by_id: dict[str, dict], data: Data) -> Path:
    path = OUT / f"{rec.id}.trig"
    if path.exists():  # keep the file and its date if the content is the same
        old = read(path.read_text(encoding="utf-8"))
        old_date = next((o for _, _, o, _ in old.quads((NANOPUB, DCTERMS["created"], None, None))), None)
        if old_date is not None and quads(build(rec, record, by_id, data, old_date)) == quads(old):
            print(f"{path.relative_to(REPO)} is up to date")
            return path
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    ds = build(rec, record, by_id, data, Literal(now, datatype=XSD.dateTime))
    text = ds.serialize(format="trig")
    if quads(read(text)) != quads(ds) or {q[3] for q in quads(ds)} != {str(g) for g in GRAPHS}:
        raise ExportError(f"{rec.id}: the TriG text does not read back as four complete graphs")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(REPO)} ({len(quads(ds))} statements, unsigned)")
    return path


def publish_test(path: Path) -> None:
    from nanopub import Nanopub, NanopubConf, load_profile
    from nanopub.profile import ProfileError

    try:
        profile = load_profile()
    except ProfileError:
        raise ExportError("no nanopub profile found; see the notes at the top of this script") from None
    if str(profile.agent_id) != str(CREATOR):
        raise ExportError(f"the nanopub profile belongs to {profile.agent_id}, but the creator is {CREATOR}")
    signed = Nanopub(rdf=read(path.read_text(encoding="utf-8")), conf=NanopubConf(profile=profile, use_test_server=True))
    if "test." not in signed.conf.use_server:
        raise ExportError(f"expected a test server, got {signed.conf.use_server}; nothing was sent")
    signed.pubinfo.add((NANOPUB, RDF.type, NPX["ExampleNanopub"]))  # marks it as a test for everyone who finds it
    signed.sign()
    if not signed.is_valid:
        raise ExportError(f"{path.stem}: the signed nanopublication is not valid")
    target = OUT / "test" / path.name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(signed.serialize(format="trig"), encoding="utf-8", newline="\n")
    signed.publish()
    print(f"sent {path.stem} to the test server as {signed.source_uri}")
    print(f"  view: {signed.conf.use_server}{str(signed.source_uri).rsplit('/', 1)[-1]}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build nanopublications for the Mute exhibitions")
    parser.add_argument("--publish-test", action="store_true", help="also sign them and send them to the test server")
    args = parser.parse_args()
    data = load()
    problems = check(data)
    try:
        if problems:
            raise ExportError("\n  ".join(problems))
        exporter = Exporter(data)
        records = exporter.run()
        if problems := validate(records, exporter.base):
            raise ExportError("\n  ".join(problems[:50]))
        by_id = {r["id"]: r for r in records.values()}
        # Write all drafts first: importing nanopub changes how rdflib writes dates, so later drafts would look different.
        paths = [write_unsigned(rec, records[("event", rec.id)], by_id, data)
                 for rec in data.records.values() if rec.cls == "exhibition"]
        if args.publish_test:
            for path in paths:
                publish_test(path)
    except ExportError as e:
        print(f"Stopped, no further files written:\n  {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
