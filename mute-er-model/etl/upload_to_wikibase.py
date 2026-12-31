#!/usr/bin/env python3
"""
upload_to_wikibase.py - load xml/mute-issues.xml into a Wikibase.

Standard library only (the workspace Python is 3.16 alpha without wheels), using
the MediaWiki Action API (login with a bot password or the admin account).

Two-step pattern (same idea as the ClimateKG authors uploader):

  bootstrap   Create the "Issue" class item and all properties, plus a
              "Wikidata equivalent" property. Writes the created IDs to
              mute-er-model/output/bootstrap.<target>.json  (gitignored).
  import      Read bootstrap.<target>.json, create one item per <issue>.
              Idempotent: an item is skipped if one already carries the same
              Mute local ID (looked up through the API search + claim check).
  status      Set the QA status of the existing issue items to the value in the
              XML (and refresh the description of that property). Idempotent.
  wikidata    Add the "Wikidata item" link to every issue, from
              output/wikidata_items.csv (upload_to_wikidata.py). Idempotent.
  reconcile   Compare the IDs in bootstrap.<target>.json with the wiki, for use
              after the wiki was reset or its content replaced. IDs the wiki does
              not have are removed from the file (a .bak.json copy is kept), so
              'bootstrap' or 'extend' creates them again. Stops if an ID belongs
              to something else.

Cover images (need the Wikibase Local Media extension, which provides the
"localMedia" datatype; it ships with the Wikibase image):

  extend      Create properties/items that were added to PROPERTIES / ITEMS after
              the bootstrap (image, copyright license, Commons category, the
              CC BY-SA 4.0 item) and record them in bootstrap.<target>.json.
              Idempotent.
  images      Upload the cover files (images/mute-covers/) to the wiki, with a
              description page (licence, categories), and create the category
              pages. Skips files already uploaded with the same SHA-1.
  covers      Add the "image" statement (qualifiers: copyright license, Commons
              category) to every issue item that has a <cover_image>. Idempotent.

Environment variables
  WB_TARGET      local | prod                 (default: local)
  WB_API         MediaWiki API URL            (default by target)
  WB_USER        login name                   (default: admin)
  WB_PASSWORD    password                     (required; never printed)
  DRY_RUN        true -> print only
  LIMIT, OFFSET  process a slice of the issues
  COVERS_DIR     folder with the cover files (default: <repo>/images/mute-covers)

Usage
  $env:WB_PASSWORD = "..."          # type it yourself, do not paste into chat
  python mute-er-model/etl/upload_to_wikibase.py bootstrap
  python mute-er-model/etl/upload_to_wikibase.py import
  python mute-er-model/etl/upload_to_wikibase.py extend
  python mute-er-model/etl/upload_to_wikibase.py images
  python mute-er-model/etl/upload_to_wikibase.py covers
  python mute-er-model/etl/upload_to_wikibase.py status
  python mute-er-model/etl/upload_to_wikibase.py wikidata
  python mute-er-model/etl/upload_to_wikibase.py reconcile
"""

from __future__ import annotations

import csv
import hashlib
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COVERS_DIR = Path(os.getenv("COVERS_DIR", str(ROOT.parent / "images" / "mute-covers")))
XML_PATH = ROOT / "xml" / "mute-issues.xml"
TARGET = os.getenv("WB_TARGET", "local")
STATE_PATH = ROOT / "output" / f"bootstrap.{TARGET}.json"
WIKIDATA_ITEMS_PATH = ROOT / "output" / "wikidata_items.csv"
LOG_PATH = ROOT / "output" / f"upload_log.{TARGET}.json"

DEFAULT_API = {
    "local": "http://localhost:8091/w/api.php",
    "prod": "https://corpus.metamute.org/w/api.php",
}
API = os.getenv("WB_API", DEFAULT_API.get(TARGET, DEFAULT_API["local"]))
USER = os.getenv("WB_USER", "admin")
PASSWORD = os.getenv("WB_PASSWORD", "")
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
LIMIT = int(os.getenv("LIMIT", "0"))
OFFSET = int(os.getenv("OFFSET", "0"))

# ---------------------------------------------------------------------------
# Schema: key -> (label, description, datatype, wikidata equivalent)
# Wikidata IDs verified live 2026-11-18.
# ---------------------------------------------------------------------------
PROPERTIES: dict[str, tuple[str, str, str, str]] = {
    "instance_of":      ("instance of", "Class this item is an instance of", "wikibase-item", "P31"),
    "local_id":         ("Mute issue ID", "Stable local identifier of a Mute issue (MI001...)", "external-id", ""),
    "series":           ("published in", "Series (periodical) the issue was published in", "wikibase-item", "P1433"),
    "title":            ("title", "Thematic title of the issue", "monolingualtext", "P1476"),
    "volume":           ("volume", "Volume number", "string", "P478"),
    "number":           ("issue number", "Issue number within the volume", "string", "P433"),
    "publication_date": ("publication date", "Date the issue was published (month precision)", "time", "P577"),
    "issn":             ("ISSN", "ISSN of the series", "external-id", "P236"),
    "issn_issue_token": ("issue ISSN token", "Per-issue ISSN-style token used by Mute (local convention)", "external-id", ""),
    "isbn13":           ("ISBN-13", "ISBN-13 of the issue (checksum valid only)", "external-id", "P212"),
    "isbn_raw":         ("ISBN as catalogued", "ISBN string as written in the source, not validated", "string", ""),
    "source_url":       ("described at URL", "Web page of the issue on metamute.org", "url", "P953"),
    "language":         ("language of work", "Language of the issue", "wikibase-item", "P407"),
    "edition_note":     ("edition note", "Edition statement, e.g. second edition", "string", ""),
    "insert_note":      ("insert note", "Inserts, CDs or booklets issued with the issue", "string", ""),
    "sort_key":         ("sort key", "Chronological + printed order key", "string", ""),
    "qa_status":        ("QA status", "Cataloguing review status (draft, or the signed-off release, e.g. v1.0)", "string", ""),
    "label_raw":        ("source issue string", "Original issue string from the source spreadsheet", "string", ""),
    "wikidata_equiv":   ("Wikidata equivalent", "URL of the equivalent Wikidata property or item", "url", ""),
    "wikidata_item":    ("Wikidata item", "URL of the matching Wikidata item for this entity", "url", ""),
    # Added with the cover images (run 'extend' on a wiki that was bootstrapped before).
    "image":            ("image", "Cover image of the issue (file uploaded to this wiki)", "localMedia", "P18"),
    "license":          ("copyright license", "Copyright license of the work or file", "wikibase-item", "P275"),
    "commons_category": ("Commons category", "Name of the Wikimedia Commons category, without the Category: prefix", "string", "P373"),
    "creator":          ("creator", "Maker of the work or file (person, group or organisation)", "wikibase-item", "P170"),
}

# Items created at bootstrap: key -> (label, description, wikidata equivalent)
ITEMS: dict[str, tuple[str, str, str]] = {
    "class_issue":   ("Issue", "An issue of a periodical (Mute)", "http://www.wikidata.org/entity/Q28869365"),
    "series_mute":   ("Mute", "Mute magazine (periodical)", "http://www.wikidata.org/entity/Q6943763"),
    "lang_en":       ("English", "English language", "http://www.wikidata.org/entity/Q1860"),
    "license_cc_by_sa_4": ("CC BY-SA 4.0", "Creative Commons Attribution-ShareAlike 4.0 International licence",
                           "http://www.wikidata.org/entity/Q18199165"),
    "author_mrchristian": ("Mrchristian", "Wikimedia Commons user; credited author of the Mute cover images", ""),
}

# Left out of 'bootstrap' and created by 'extend' after the import, so that a rebuilt wiki numbers
# its issues like production (MI001 = Q4). Published links and QR codes use those item IDs.
ITEMS_AFTER_IMPORT = {"license_cc_by_sa_4", "author_mrchristian"}

# Extra statements for items created above: key -> [(property key, datatype, value)]
ITEM_CLAIMS = {
    "author_mrchristian": [("source_url", "url", "https://commons.wikimedia.org/wiki/User:Mrchristian")],
}

# Author name used in the XML (<author>) -> key in ITEMS. "Mute magazine" is the series item.
AUTHOR_ITEMS = {"Mrchristian": "author_mrchristian", "Mute magazine": "series_mute"}

# Licence code used in the XML (<license>) -> key in ITEMS, and the licence page for the file description.
LICENSE_ITEMS = {"CC-BY-SA-4.0": "license_cc_by_sa_4"}
LICENSE_URLS = {"CC-BY-SA-4.0": "https://creativecommons.org/licenses/by-sa/4.0/"}


# ---------------------------------------------------------------------------
# Minimal MediaWiki API client
# ---------------------------------------------------------------------------
class Api:
    def __init__(self, url: str) -> None:
        self.url = url
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self.csrf = ""

    def call(self, params: dict, post: bool = False) -> dict:
        params = {**params, "format": "json"}
        data = urllib.parse.urlencode(params).encode()
        if post:
            req = urllib.request.Request(self.url, data=data)
        else:
            req = urllib.request.Request(f"{self.url}?{data.decode()}")
        req.add_header("User-Agent", "corpus-mute-uploader/0.1 (Mute Publishing)")
        with self.opener.open(req, timeout=60) as r:
            out = json.load(r)
        if "error" in out:
            raise RuntimeError(f"API error: {out['error']}")
        return out

    def login(self, user: str, password: str) -> None:
        tok = self.call({"action": "query", "meta": "tokens", "type": "login"})
        lt = tok["query"]["tokens"]["logintoken"]
        res = self.call(
            {"action": "login", "lgname": user, "lgpassword": password, "lgtoken": lt},
            post=True,
        )
        if res["login"]["result"] != "Success":
            raise RuntimeError(f"Login failed: {res['login'].get('reason', res['login']['result'])}")
        self.csrf = self.call({"action": "query", "meta": "tokens"})["query"]["tokens"]["csrftoken"]

    def edit_entity(self, data: dict, new: str | None = None) -> dict:
        params = {
            "action": "wbeditentity",
            "data": json.dumps(data, ensure_ascii=False),
            "token": self.csrf,
            "bot": "1",
        }
        if new:
            params["new"] = new
        for attempt in range(3):
            try:
                return self.call(params, post=True)
            except RuntimeError as exc:
                if "ratelimit" in str(exc).lower() and attempt < 2:
                    time.sleep(5)
                    continue
                raise
        raise RuntimeError("unreachable")

    def upload_file(self, name: str, path: Path, text: str, comment: str) -> dict:
        """action=upload with the file as multipart/form-data (files are up to ~55 MB)."""
        boundary = uuid.uuid4().hex
        fields = {"action": "upload", "format": "json", "filename": name, "text": text,
                  "comment": comment, "token": self.csrf, "ignorewarnings": "1"}
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                      f'filename="upload.jpg"\r\nContent-Type: application/octet-stream\r\n\r\n').encode())
        parts.append(path.read_bytes())
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        req = urllib.request.Request(self.url, data=b"".join(parts))
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        req.add_header("User-Agent", "corpus-mute-uploader/0.1 (Mute Publishing)")
        with self.opener.open(req, timeout=900) as r:
            out = json.load(r)
        if "error" in out:
            raise RuntimeError(f"API error: {out['error']}")
        return out


# ---------------------------------------------------------------------------
# Snak builders
# ---------------------------------------------------------------------------
def snak(pid: str, datatype: str, value) -> dict:
    base = {"snaktype": "value", "property": pid}
    if datatype in ("string", "external-id", "url", "localMedia"):
        base.update(datatype=datatype, datavalue={"value": value, "type": "string"})
    elif datatype == "wikibase-item":
        base.update(datatype=datatype, datavalue={
            "value": {"entity-type": "item", "numeric-id": int(value[1:]), "id": value},
            "type": "wikibase-entityid"})
    elif datatype == "monolingualtext":
        base.update(datatype=datatype, datavalue={
            "value": {"text": value[0], "language": value[1]}, "type": "monolingualtext"})
    elif datatype == "time":
        year, month, day = (value.split("-") + ["00"])[:3]  # YYYY-MM or YYYY-MM-DD
        base.update(datatype=datatype, datavalue={
            "value": {"time": f"+{year}-{month}-{day}T00:00:00Z", "timezone": 0, "before": 0,
                      "after": 0, "precision": 10 if day == "00" else 11,
                      "calendarmodel": "http://www.wikidata.org/entity/Q1985727"},
            "type": "time"})
    else:
        raise ValueError(datatype)
    return base


def claim(pid: str, datatype: str, value) -> dict:
    return {"mainsnak": snak(pid, datatype, value), "type": "statement", "rank": "normal"}


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------
def bootstrap(api: Api) -> None:
    if STATE_PATH.exists():
        sys.exit(f"{STATE_PATH} exists - bootstrap already done for '{TARGET}'. Delete it only if the wiki was reset.")
    state: dict = {"target": TARGET, "api": API, "properties": {}, "items": {}}
    create_missing(api, state, skip_items=ITEMS_AFTER_IMPORT)
    if not DRY_RUN:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"\nSaved {STATE_PATH}")


def extend(api: Api) -> None:
    """Create the properties/items in PROPERTIES / ITEMS that the state file does not know yet."""
    if not STATE_PATH.exists():
        sys.exit(f"{STATE_PATH} missing - run 'bootstrap' first.")
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    create_missing(api, state)
    if not DRY_RUN:
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"\nSaved {STATE_PATH}")


def reconcile(api: Api) -> None:
    """Drop IDs from the state file that the wiki does not have (wiki reset or content replaced)."""
    if not STATE_PATH.exists():
        print("No state file yet - nothing to check.")
        return
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    known = [(kind, key, eid) for kind in ("properties", "items") for key, eid in state[kind].items()]
    ids = [eid for _kind, _key, eid in known]
    found: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        found.update(api.call({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]),
                               "props": "labels", "languages": "en"})["entities"])

    missing, wrong = [], []
    for kind, key, eid in known:
        if "missing" in found[eid]:
            missing.append((kind, key, eid))
            continue
        expected = {"properties": PROPERTIES, "items": ITEMS}[kind].get(key)
        label = found[eid].get("labels", {}).get("en", {}).get("value", "")
        if expected and label != expected[0]:
            wrong.append(f"  {eid} should be '{expected[0]}' but is '{label}'")
    if wrong:
        sys.exit(f"{STATE_PATH.name} does not match this wiki:\n" + "\n".join(wrong)
                 + "\nNothing was changed. Correct the IDs in that file before loading.")
    if not missing:
        print(f"All {len(known)} IDs in {STATE_PATH.name} exist on the wiki.")
        return

    print(f"Not on this wiki: {', '.join(eid for _kind, _key, eid in missing)}")
    if DRY_RUN:
        return
    backup = STATE_PATH.with_suffix(".bak.json")
    backup.write_bytes(STATE_PATH.read_bytes())
    if len(missing) == len(known):
        STATE_PATH.unlink()
        print(f"The wiki is new: moved {STATE_PATH.name} to {backup.name}. Next step: bootstrap.")
        return
    for kind, key, _eid in missing:
        del state[kind][key]
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"Removed them from {STATE_PATH.name} (copy: {backup.name}). Next step: extend.")


def create_missing(api: Api, state: dict, skip_items: set[str] = frozenset()) -> None:
    new_props = {k: v for k, v in PROPERTIES.items() if k not in state["properties"]}
    new_items = {k: v for k, v in ITEMS.items() if k not in state["items"] and k not in skip_items}
    if not new_props and not new_items:
        print("Nothing to create: every property and item is already in the state file.")
        return

    # 1. Properties (labels/descriptions only first, so equivalence can refer to them)
    for key, (label, desc, dtype, _wd) in new_props.items():
        data = {"labels": {"en": {"language": "en", "value": label}},
                "descriptions": {"en": {"language": "en", "value": desc}},
                "datatype": dtype}
        if DRY_RUN:
            print(f"[dry] property {key}: {label} ({dtype})")
            state["properties"][key] = f"P_{key}"
            continue
        res = api.edit_entity(data, new="property")
        state["properties"][key] = res["entity"]["id"]
        print(f"property {key:18} {res['entity']['id']:6} {label}")

    # 2. Items
    for key, (label, desc, _wd) in new_items.items():
        data = {"labels": {"en": {"language": "en", "value": label}},
                "descriptions": {"en": {"language": "en", "value": desc}}}
        if DRY_RUN:
            print(f"[dry] item {key}: {label}")
            state["items"][key] = f"Q_{key}"
            continue
        res = api.edit_entity(data, new="item")
        state["items"][key] = res["entity"]["id"]
        print(f"item     {key:18} {res['entity']['id']:6} {label}")

    # 3. Alignment statements: property/item -> Wikidata equivalent URL
    if not DRY_RUN:
        eq = state["properties"]["wikidata_equiv"]
        for key, (_l, _d, _t, wd) in new_props.items():
            if wd:
                _add_claim(api, state["properties"][key],
                           claim(eq, "url", f"http://www.wikidata.org/entity/{wd}"))
        for key, (_l, _d, wd) in new_items.items():
            if wd:
                _add_claim(api, state["items"][key], claim(eq, "url", wd))
            for pkey, dtype, value in ITEM_CLAIMS.get(key, []):
                _add_claim(api, state["items"][key], claim(state["properties"][pkey], dtype, value))


def _add_claim(api: Api, entity_id: str, cl: dict) -> None:
    api.call({"action": "wbeditentity", "id": entity_id,
              "data": json.dumps({"claims": [cl]}), "token": api.csrf, "bot": "1"}, post=True)


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
def parse_issues() -> list[dict]:
    root = ET.parse(XML_PATH).getroot()
    issues = []
    for i in root.findall("issue"):
        d = {c.tag: (c.text or "").strip() for c in i if c.tag != "cover_image"}
        d["title_lang"] = (i.find("title").get("lang", "en") if i.find("title") is not None else "en")
        cov = i.find("cover_image")
        if cov is not None:
            d["cover"] = {"file_name": cov.findtext("file_name", "").strip(),
                          "license": cov.findtext("license", "").strip(),
                          "authors": [{"name": (a.text or "").strip(), "url": a.get("url", "")}
                                      for a in cov.findall("author")],
                          "categories": [(c.text or "").strip() for c in cov.findall("commons_category")]}
        issues.append(d)
    return issues


def existing_ids(api: Api, p_local: str) -> dict[str, str]:
    """Map local ID -> item ID for items already imported.

    Reads the items themselves, not the search index: the index lags behind new edits, so a search
    can miss issues that exist (skipped covers, or duplicates when the import is run again).
    """
    ids: list[str] = []
    cont: dict = {}
    while True:
        res = api.call({"action": "query", "list": "allpages", "apnamespace": 120,
                        "apfilterredir": "nonredirects", "aplimit": "max", **cont})
        ids += [page["title"].split(":")[-1] for page in res["query"]["allpages"]]
        cont = res.get("continue", {})
        if not cont:
            break

    found: dict[str, str] = {}
    for i in range(0, len(ids), 50):
        entities = api.call({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]),
                             "props": "claims"})["entities"]
        for ent, data in entities.items():
            for c in data.get("claims", {}).get(p_local, []):
                found[c["mainsnak"]["datavalue"]["value"]] = ent
    return found


def item_data(d: dict, P: dict, I: dict) -> dict:
    desc = f"Mute magazine issue, {d['publication_date']}"
    claims = [claim(P["local_id"], "external-id", d["local_id"])]
    # "instance of" is added once the bootstrap has created that property;
    # until then the class link is held by the series + issue statements.
    if P.get("instance_of"):
        claims.append(claim(P["instance_of"], "wikibase-item", I["class_issue"]))
    claims.append(claim(P["series"], "wikibase-item", I["series_mute"]))
    if d.get("title"):
        claims.append(claim(P["title"], "monolingualtext", (d["title"], d["title_lang"])))
    claims.append(claim(P["volume"], "string", d["volume"]))
    claims.append(claim(P["number"], "string", d["number"]))
    claims.append(claim(P["publication_date"], "time", d["publication_date"]))
    claims.append(claim(P["issn"], "external-id", d["issn_print"]))
    claims.append(claim(P["issn_issue_token"], "external-id", d["issn_issue_token"]))
    if d.get("isbn13"):
        claims.append(claim(P["isbn13"], "external-id", d["isbn13"]))
    if d.get("isbn_raw"):
        claims.append(claim(P["isbn_raw"], "string", d["isbn_raw"]))
    claims.append(claim(P["source_url"], "url", d["source_url"]))
    claims.append(claim(P["language"], "wikibase-item", I["lang_en"]))
    for k in ("edition_note", "insert_note"):
        if d.get(k):
            claims.append(claim(P[k], "string", d[k]))
    claims.append(claim(P["sort_key"], "string", d["sort_key"]))
    claims.append(claim(P["qa_status"], "string", d["qa_status"]))
    claims.append(claim(P["label_raw"], "string", d["label_raw"]))
    return {
        "labels": {"en": {"language": "en", "value": d["label"]}},
        "descriptions": {"en": {"language": "en", "value": desc}},
        "claims": claims,
    }


def do_import(api: Api) -> None:
    if not STATE_PATH.exists():
        sys.exit(f"{STATE_PATH} missing - run 'bootstrap' first.")
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    P, I = state["properties"], state["items"]

    issues = parse_issues()
    if OFFSET:
        issues = issues[OFFSET:]
    if LIMIT:
        issues = issues[:LIMIT]
    print(f"{len(issues)} issues to process (target={TARGET}, api={API})")

    done = {} if DRY_RUN else existing_ids(api, P["local_id"])
    log, created, skipped, errors = [], 0, 0, 0
    for n, d in enumerate(issues, 1):
        if d["local_id"] in done:
            print(f"[{n}] {d['local_id']} exists as {done[d['local_id']]} - skipped")
            skipped += 1
            continue
        data = item_data(d, P, I)
        if DRY_RUN:
            print(f"[{n}] [dry] {d['local_id']} {d['label']} ({len(data['claims'])} claims)")
            continue
        try:
            res = api.edit_entity(data, new="item")
            qid = res["entity"]["id"]
            print(f"[{n}] {d['local_id']} -> {qid}  {d['label']}")
            log.append({"local_id": d["local_id"], "qid": qid})
            created += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[{n}] {d['local_id']} ERROR {exc}")
            log.append({"local_id": d["local_id"], "error": str(exc)})
            errors += 1
    if not DRY_RUN:
        LOG_PATH.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nCreated {created}  skipped {skipped}  errors {errors}")


def file_sha1(api: Api, name: str) -> str | None:
    """SHA-1 (hex) of File:<name> on the wiki, or None if the file does not exist."""
    res = api.call({"action": "query", "titles": f"File:{name}", "prop": "imageinfo", "iiprop": "sha1"})
    for page in res["query"]["pages"].values():
        if "imageinfo" in page:
            return page["imageinfo"][0]["sha1"]
    return None


def file_text(api: Api, name: str) -> str | None:
    """Current wikitext of File:<name>, or None."""
    res = api.call({"action": "query", "titles": f"File:{name}", "prop": "revisions",
                    "rvprop": "content", "rvslots": "main"})
    for page in res["query"]["pages"].values():
        if "revisions" in page:
            return page["revisions"][0]["slots"]["main"]["*"]
    return None


def file_description(d: dict, qid: str) -> str:
    cov = d["cover"]
    lic_url = LICENSE_URLS.get(cov["license"], "")
    lines = [
        "== Summary ==",
        f"Cover of [[Item:{qid}|{d['label']}]] (Mute magazine), published {d['publication_date']}.",
        "",
        f"* Source: {d['source_url']}",
        f"* Licence: [{lic_url} {cov['license']}]",
        "* Author: " + ", ".join(f"[{a['url']} {a['name']}]" if a["url"] else a["name"] for a in cov["authors"]),
        "",
    ]
    lines += [f"[[Category:{c}]]" for c in cov["categories"]]
    return "\n".join(lines) + "\n"


def load_state_and_issues() -> tuple[dict, dict, list[dict]]:
    if not STATE_PATH.exists():
        sys.exit(f"{STATE_PATH} missing - run 'bootstrap' first.")
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if "image" not in state["properties"]:
        sys.exit("State file has no 'image' property - run 'extend' first.")
    issues = [d for d in parse_issues() if d.get("cover")]
    if OFFSET:
        issues = issues[OFFSET:]
    if LIMIT:
        issues = issues[:LIMIT]
    return state["properties"], state["items"], issues


def do_images(api: Api) -> None:
    P, _I, issues = load_state_and_issues()
    qids = {} if DRY_RUN else existing_ids(api, P["local_id"])
    print(f"{len(issues)} cover files to process from {COVERS_DIR}")

    # Category pages (createonly: never overwrite an existing page)
    cats = sorted({c for d in issues for c in d["cover"]["categories"]})
    for c in cats:
        if DRY_RUN:
            print(f"[dry] Category:{c}")
            continue
        try:
            api.call({"action": "edit", "title": f"Category:{c}", "createonly": "1", "token": api.csrf,
                      "text": f"Cover images of Mute magazine. Category name matches the Wikimedia Commons category '{c}'.",
                      "summary": "Create category for cover images"}, post=True)
            print(f"category {c} created")
        except RuntimeError as exc:
            if "articleexists" not in str(exc):
                raise
            print(f"category {c} exists")

    up = skipped = errors = 0
    for n, d in enumerate(issues, 1):
        name = d["cover"]["file_name"]
        path = COVERS_DIR / name
        if not path.exists():
            print(f"[{n}] {d['local_id']} MISSING FILE {path}")
            errors += 1
            continue
        if DRY_RUN:
            print(f"[{n}] [dry] {d['local_id']} upload {name} ({path.stat().st_size / 1e6:.1f} MB)")
            continue
        local_sha1 = hashlib.sha1(path.read_bytes()).hexdigest()
        qid = qids.get(d["local_id"])
        if not qid:
            print(f"[{n}] {d['local_id']} has no item yet - run 'import' first")
            errors += 1
            continue
        if file_sha1(api, name) == local_sha1:
            wanted = file_description(d, qid)
            if (file_text(api, name) or "").strip() != wanted.strip():
                api.call({"action": "edit", "title": f"File:{name}", "text": wanted, "token": api.csrf,
                          "summary": "Update file description", "nocreate": "1"}, post=True)
                print(f"[{n}] {d['local_id']} {name} already uploaded - description updated")
            else:
                print(f"[{n}] {d['local_id']} {name} already uploaded - skipped")
            skipped += 1
            continue
        try:
            res = api.upload_file(name, path, file_description(d, qid), "Upload Mute magazine cover")
            print(f"[{n}] {d['local_id']} {name} -> {res['upload'].get('result')}")
            up += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[{n}] {d['local_id']} ERROR {exc}")
            errors += 1
    print(f"\nUploaded {up}  skipped {skipped}  errors {errors}")


def do_covers(api: Api) -> None:
    P, I, issues = load_state_and_issues()
    qids = {} if DRY_RUN else existing_ids(api, P["local_id"])
    added = skipped = errors = 0
    for n, d in enumerate(issues, 1):
        cov = d["cover"]
        if DRY_RUN:
            print(f"[{n}] [dry] {d['local_id']} image = {cov['file_name']}, license {cov['license']}, "
                  f"{len(cov['categories'])} categories")
            continue
        qid = qids.get(d["local_id"])
        if not qid:
            print(f"[{n}] {d['local_id']} has no item - run 'import' first")
            errors += 1
            continue
        have = api.call({"action": "wbgetclaims", "entity": qid, "property": P["image"]}).get("claims", {})
        authors = [I[AUTHOR_ITEMS[a["name"]]] for a in cov["authors"]]
        if have.get(P["image"]):
            existing = have[P["image"]][0]
            if authors and P["creator"] not in existing.get("qualifiers", {}):
                for item_id in authors:
                    api.call({"action": "wbsetqualifier", "claim": existing["id"], "property": P["creator"],
                              "snaktype": "value", "token": api.csrf, "bot": "1",
                              "value": json.dumps({"entity-type": "item", "numeric-id": int(item_id[1:])})},
                             post=True)
                print(f"[{n}] {d['local_id']} {qid} image exists - creator qualifiers added")
                added += 1
            else:
                print(f"[{n}] {d['local_id']} {qid} already has an image - skipped")
                skipped += 1
            continue
        if file_sha1(api, cov["file_name"]) is None:
            print(f"[{n}] {d['local_id']} File:{cov['file_name']} not on the wiki - run 'images' first")
            errors += 1
            continue
        lic_key = LICENSE_ITEMS.get(cov["license"])
        if not lic_key:
            print(f"[{n}] {d['local_id']} unknown license {cov['license']!r}")
            errors += 1
            continue
        cl = claim(P["image"], "localMedia", cov["file_name"])
        cl["qualifiers"] = {
            P["license"]: [snak(P["license"], "wikibase-item", I[lic_key])],
            P["creator"]: [snak(P["creator"], "wikibase-item", a) for a in authors],
            P["commons_category"]: [snak(P["commons_category"], "string", c) for c in cov["categories"]],
        }
        cl["qualifiers-order"] = [P["license"], P["creator"], P["commons_category"]]
        try:
            _add_claim(api, qid, cl)
            print(f"[{n}] {d['local_id']} {qid} image added")
            added += 1
        except Exception as exc:  # noqa: BLE001
            print(f"[{n}] {d['local_id']} {qid} ERROR {exc}")
            errors += 1
    print(f"\nAdded {added}  skipped {skipped}  errors {errors}")


def do_status(api: Api) -> None:
    P = json.loads(STATE_PATH.read_text(encoding="utf-8"))["properties"]
    pid = P["qa_status"]
    issues = parse_issues()[OFFSET:][:LIMIT or None]
    qids = existing_ids(api, P["local_id"])

    description = PROPERTIES["qa_status"][1]
    prop = api.call({"action": "wbgetentities", "ids": pid, "props": "descriptions"})["entities"][pid]
    if prop.get("descriptions", {}).get("en", {}).get("value") != description:
        print(f"{'[dry] ' if DRY_RUN else ''}{pid} description -> {description}")
        if not DRY_RUN:
            api.call({"action": "wbsetdescription", "id": pid, "language": "en", "value": description,
                      "token": api.csrf, "bot": "1"}, post=True)

    changed = skipped = errors = 0
    for n, d in enumerate(issues, 1):
        qid, wanted = qids.get(d["local_id"]), d["qa_status"]
        if not qid:
            print(f"[{n}] {d['local_id']} has no item - run 'import' first")
            errors += 1
            continue
        have = api.call({"action": "wbgetclaims", "entity": qid, "property": pid}).get("claims") or {}
        claims = have.get(pid, [])
        if len(claims) > 1:
            print(f"[{n}] {d['local_id']} {qid} has {len(claims)} QA status values - fix by hand")
            errors += 1
            continue
        old = claims[0]["mainsnak"]["datavalue"]["value"] if claims else "(none)"
        if old == wanted:
            skipped += 1
            continue
        if not DRY_RUN:
            cl = claim(pid, "string", wanted)
            if claims:
                cl["id"] = claims[0]["id"]
            _add_claim(api, qid, cl)
        print(f"[{n}] {'[dry] ' if DRY_RUN else ''}{d['local_id']} {qid} {old} -> {wanted}")
        changed += 1
    print(f"\nChanged {changed}  already set {skipped}  errors {errors}")
    if errors:
        sys.exit(1)


def do_wikidata(api: Api) -> None:
    P = json.loads(STATE_PATH.read_text(encoding="utf-8"))["properties"]
    pid = P["wikidata_item"]
    with open(WIKIDATA_ITEMS_PATH, newline="", encoding="utf-8") as f:
        wikidata = {r["local_id"]: r["wikidata_qid"] for r in csv.DictReader(f)}
    issues = parse_issues()[OFFSET:][:LIMIT or None]
    qids = existing_ids(api, P["local_id"])

    added = skipped = errors = 0
    for n, d in enumerate(issues, 1):
        qid, wd = qids.get(d["local_id"]), wikidata.get(d["local_id"])
        if not qid or not wd:
            print(f"[{n}] {d['local_id']} has no {'item on this wiki' if not qid else 'Wikidata item in the list'}")
            errors += 1
            continue
        url = f"http://www.wikidata.org/entity/{wd}"
        have = api.call({"action": "wbgetclaims", "entity": qid, "property": pid}).get("claims") or {}
        values = [c["mainsnak"]["datavalue"]["value"] for c in have.get(pid, [])]
        if values == [url]:
            skipped += 1
            continue
        if values:
            print(f"[{n}] {d['local_id']} {qid} already links to {', '.join(values)}, expected {url} - fix by hand")
            errors += 1
            continue
        if not DRY_RUN:
            _add_claim(api, qid, claim(pid, "url", url))
        print(f"[{n}] {'[dry] ' if DRY_RUN else ''}{d['local_id']} {qid} -> {url}")
        added += 1
    print(f"\nAdded {added}  already set {skipped}  errors {errors}")
    if errors:
        sys.exit(1)


def main() -> int:
    steps = ("bootstrap", "extend", "import", "images", "covers", "status", "wikidata", "reconcile")
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        print(__doc__)
        return 2
    api = Api(API)
    if not DRY_RUN:
        if not PASSWORD:
            sys.exit("WB_PASSWORD is not set (set it in your shell; never paste it into chat).")
        api.login(USER, PASSWORD)
    {"bootstrap": bootstrap, "extend": extend, "import": do_import,
     "images": do_images, "covers": do_covers, "status": do_status, "wikidata": do_wikidata,
     "reconcile": reconcile}[sys.argv[1]](api)
    return 0


if __name__ == "__main__":
    sys.exit(main())
