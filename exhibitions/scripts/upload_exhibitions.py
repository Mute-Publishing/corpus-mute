#!/usr/bin/env python3
"""
upload_exhibitions.py - load xml/mute-exhibitions.xml into a Wikibase.

Uses the API client, state file and environment variables of
mute-er-model/etl/upload_to_wikibase.py (WB_TARGET, WB_API, WB_USER, WB_PASSWORD, DRY_RUN).
Normally started with  wikibase-deploy/scripts/local-load.sh exhibitions [--dry]

Steps
  1. Check the XML, and that the IDs in bootstrap.<target>.json belong to this wiki.
  2. Create missing properties and classes.
  3. Create missing items (found by their exhibition record ID).
  4. Add missing statements and references. If a single-valued statement has another value on the
     wiki, for example a corrected date, that statement is changed.

Can be run again at any time. Nothing is ever deleted: values that are on the wiki but not in the
XML are only reported.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "mute-er-model" / "etl"))

import upload_to_wikibase as wb  # noqa: E402
from exhibition_data import CLASSES, PROPS, Data, Record, check, load  # noqa: E402

WIKIDATA = "http://www.wikidata.org/entity/"


def en(text: str) -> dict:
    return {"en": {"language": "en", "value": text}}


def state_key(prop: str) -> str:
    return PROPS[prop].get("state_key", prop)


def chunks(items: list, size: int = 50):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def entities(api: wb.Api, ids: list[str]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for part in chunks(ids):
        found.update(api.call({"action": "wbgetentities", "ids": "|".join(part)})["entities"])
    return found


def save(state: dict) -> None:
    if not wb.DRY_RUN:
        wb.STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def check_state(api: wb.Api, state: dict) -> None:
    """Stop if an ID in the state file is something else on this wiki."""
    expected = {state["properties"][state_key(k)]: p["label"] for k, p in PROPS.items()
                if state_key(k) in state["properties"]}
    expected |= {state["items"][f"class_{k}"]: c["label"] for k, c in CLASSES.items()
                 if f"class_{k}" in state["items"]}
    found = entities(api, list(expected))
    wrong = [f"{eid} should be '{label}'" for eid, label in expected.items()
             if found[eid].get("labels", {}).get("en", {}).get("value") != label]
    if wrong:
        sys.exit(f"{wb.STATE_PATH.name} does not match this wiki, nothing was changed:\n  " + "\n  ".join(wrong)
                 + "\nRun 'upload_to_wikibase.py reconcile' first.")


def create_schema(api: wb.Api, state: dict) -> None:
    P, I = state["properties"], state["items"]
    for key, p in PROPS.items():
        if state_key(key) in P:
            continue
        if "state_key" in p:
            sys.exit(f"Property '{p['label']}' is missing. Run 'bootstrap' and 'extend' of upload_to_wikibase.py first.")
        print(f"{'[dry] ' if wb.DRY_RUN else ''}new property: {p['label']} ({p['datatype']})")
        if wb.DRY_RUN:
            continue
        claims = [wb.claim(P["wikidata_equiv"], "url", WIKIDATA + p["wikidata"])] if p["wikidata"] else []
        res = api.edit_entity({"labels": en(p["label"]), "descriptions": en(p["description"]),
                               "datatype": p["datatype"], "claims": claims}, new="property")
        P[key] = res["entity"]["id"]
        save(state)
    for key, c in CLASSES.items():
        if f"class_{key}" in I:
            continue
        print(f"{'[dry] ' if wb.DRY_RUN else ''}new class: {c['label']}")
        if wb.DRY_RUN:
            continue
        claims = [wb.claim(P["wikidata_equiv"], "url", WIKIDATA + c["wikidata"])] if c["wikidata"] else []
        res = api.edit_entity({"labels": en(c["label"]), "descriptions": en(c["description"]), "claims": claims}, new="item")
        I[f"class_{key}"] = res["entity"]["id"]
        save(state)


def create_items(api: wb.Api, state: dict, data: Data) -> dict[str, str]:
    """Every record gets an item with label and record ID first, so that statements can point to it."""
    pid = state["properties"].get("record_id")
    qids = wb.existing_ids(api, pid) if pid else {}
    new = [r for r in data.records.values() if r.id not in qids]
    print(f"{len(data.records)} records, {len(new)} new items")
    for rec in new:
        if wb.DRY_RUN:
            print(f"[dry] {rec.id} {rec.label}")
            continue
        res = api.edit_entity({"labels": en(rec.label), "descriptions": en(rec.description),
                               "claims": [wb.claim(pid, "external-id", rec.id)]}, new="item")
        qids[rec.id] = res["entity"]["id"]
        print(f"{rec.id} -> {qids[rec.id]}  {rec.label}")
    return qids


def value_of(snak: dict):
    """Comparable form of a snak value, independent of how the wiki serialises it."""
    value = snak.get("datavalue", {}).get("value")
    if isinstance(value, dict):
        if "id" in value:
            return value["id"]
        if "text" in value:
            return value["language"], value["text"]
        if "time" in value:
            return value["time"], value["precision"]
    return value


def wanted_claims(rec: Record, state: dict, data: Data, qids: dict[str, str], issues: dict[str, str]) -> dict[str, list[dict]]:
    P, I = state["properties"], state["items"]
    ref_url, ref_note = P["reference_url"], P["reference_note"]
    out = {P["instance_of"]: [wb.claim(P["instance_of"], "wikibase-item", I[f"class_{rec.cls}"])]}
    for s in rec.stmts:
        pid, datatype = P[state_key(s.prop)], PROPS[s.prop]["datatype"]
        value = {"ref": qids, "issue": issues}[s.kind][s.value] if s.kind != "text" else s.value
        if s.prop == "wikidata_item":
            value = WIKIDATA + value
        elif datatype == "monolingualtext":
            value = (value, s.lang)
        cl = wb.claim(pid, datatype, value)
        references = []
        for src in (data.sources[x] for x in s.src):
            ref = wb.snak(ref_url, "url", src.url) if src.url else wb.snak(ref_note, "string", src.text)
            references.append({"snaks": {ref["property"]: [ref]}})
        if references:
            cl["references"] = references
        out.setdefault(pid, []).append(cl)
    return out


def reference_values(cl: dict) -> list[set]:
    return [{(pid, value_of(s)) for pid, snaks in r["snaks"].items() for s in snaks} for r in cl.get("references", [])]


def changes(rec: Record, entity: dict, wanted: dict[str, list[dict]], single: set[str]) -> tuple[dict, list[str]]:
    """What has to be sent for one item, and which extra values are only on the wiki."""
    edit: dict = {}
    if entity.get("labels", {}).get("en", {}).get("value") != rec.label:
        edit["labels"] = en(rec.label)
    if entity.get("descriptions", {}).get("en", {}).get("value") != rec.description:
        edit["descriptions"] = en(rec.description)
    claims, extra = [], []
    for pid, targets in wanted.items():
        have = list(entity.get("claims", {}).get(pid, []))
        for target in targets:
            old = next((c for c in have if value_of(c["mainsnak"]) == value_of(target["mainsnak"])), None)
            if old is None and pid in single and have:
                old = have[0]
                claims.append({**target, "id": old["id"]})
            elif old is None:
                claims.append(target)
            else:
                known = reference_values(old)
                missing = [r for r, v in zip(target.get("references", []), reference_values(target)) if v not in known]
                if missing:
                    claims.append({**old, "references": old.get("references", []) + missing})
            if old is not None:
                have.remove(old)
        extra += [f"{pid} = {value_of(c['mainsnak'])}" for c in have]
    managed = set(wanted)
    extra += [f"{pid} = {value_of(c['mainsnak'])}" for pid in single - managed
              for c in entity.get("claims", {}).get(pid, [])]
    if claims:
        edit["claims"] = claims
    return edit, extra


def main() -> int:
    data = load()
    problems = check(data)
    if problems:
        print(f"{len(problems)} problem(s) in the XML, nothing was changed:", *problems, sep="\n  ")
        return 1
    if not wb.STATE_PATH.exists():
        sys.exit(f"{wb.STATE_PATH} missing - run 'bootstrap' of upload_to_wikibase.py first.")
    state = json.loads(wb.STATE_PATH.read_text(encoding="utf-8"))
    api = wb.Api(wb.API)
    if not wb.DRY_RUN:
        if not wb.PASSWORD:
            sys.exit("WB_PASSWORD is not set (set it in your shell; never paste it into chat).")
        api.login(wb.USER, wb.PASSWORD)
    print(f"target={wb.TARGET}, api={wb.API}")

    check_state(api, state)
    issues = wb.existing_ids(api, state["properties"]["local_id"])
    absent = sorted({s.value for r in data.records.values() for s in r.stmts if s.kind == "issue"} - set(issues))
    if absent:
        sys.exit(f"Issues without an item on this wiki: {', '.join(absent)}. Run 'import' first.")

    create_schema(api, state)
    qids = create_items(api, state, data)
    if wb.DRY_RUN and (len(qids) < len(data.records) or any(state_key(k) not in state["properties"] for k in PROPS)):
        print("[dry] statements are compared once the items exist")
        return 0

    single = {state["properties"][state_key(k)] for k, p in PROPS.items() if p.get("single")}
    on_wiki = entities(api, [qids[r] for r in data.records])
    changed = 0
    for rec in data.records.values():
        qid = qids[rec.id]
        edit, extra = changes(rec, on_wiki[qid], wanted_claims(rec, state, data, qids, issues), single)
        for text in extra:
            print(f"{rec.id} {qid}: only on the wiki, left as it is: {text}")
        if not edit:
            continue
        what = ", ".join([k for k in ("labels", "descriptions") if k in edit] + [f"{len(edit['claims'])} statements"] * ("claims" in edit))
        print(f"{'[dry] ' if wb.DRY_RUN else ''}{rec.id} {qid}: {what}")
        if not wb.DRY_RUN:
            api.call({"action": "wbeditentity", "id": qid, "data": json.dumps(edit, ensure_ascii=False),
                      "token": api.csrf, "bot": "1", "summary": "Exhibition record from exhibitions/xml/mute-exhibitions.xml"},
                     post=True)
        changed += 1
    print(f"\n{changed} items {'to change' if wb.DRY_RUN else 'changed'}, {len(data.records) - changed} already up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
