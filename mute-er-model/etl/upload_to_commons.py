#!/usr/bin/env python3
"""
upload_to_commons.py
--------------------
Uploads selected covers from output/commons_upload.csv (make_commons_upload.py) to Wikimedia Commons.

Without --upload it only prints what it would do. With --upload it logs in with a bot password
(https://commons.wikimedia.org/wiki/Special:BotPasswords, grants "Edit existing pages" (captions),
"Create, edit, and move pages" and "Upload new files"). The password is read from Windows Credential
Manager (generic credential "corpus-mute-commons", user name "Mrchristian@<bot name>"). Without that entry,
or on another system, the script asks for it at a hidden prompt. It never writes the password anywhere.

Each file also gets its English caption and structured data statements (licence, creators, date, ...). A file
already on Commons with the same content is not uploaded again, only what is missing is added, so a run can
be repeated. A different caption or statement already on Commons is reported and left alone. Any warning from
Commons (name taken, duplicate content, ...) stops the run; nothing is ever overwritten.

Standard library only.

Usage
  python mute-er-model/etl/upload_to_commons.py --only MI002,MI042,MI045            # dry run
  python mute-er-model/etl/upload_to_commons.py --only MI002,MI042,MI045 --upload
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import getpass
import hashlib
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
UPLOAD_CSV = ROOT / "output" / "commons_upload.csv"

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "corpus-mute-commons-upload/0.1 (https://corpus.metamute.org; User:Mrchristian)"
# The licence template says "I, the copyright holder", so only this account may upload.
ACCOUNT = "Mrchristian"
# Right needed -> the bot password grant that gives it.
GRANTS = {"mediainfo-term": "Edit existing pages", "createpage": "Create, edit, and move pages",
          "upload": "Upload new files"}
CREDENTIAL = "corpus-mute-commons"
CHUNK = 5 * 1024 * 1024
THUMB_WIDTH = 960


class UploadError(Exception):
    pass


class Commons:
    """MediaWiki API client. upload_to_wikidata.py uses it too, with its own API address and grants."""

    def __init__(self, api: str = "", grants: dict[str, str] | None = None) -> None:
        self.api = api or API
        self.grants = grants or GRANTS
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.token = ""

    def _send(self, req: urllib.request.Request) -> dict:
        req.add_header("User-Agent", USER_AGENT)
        with self.opener.open(req, timeout=300) as resp:
            data = json.load(resp)
        if "error" in data:
            raise UploadError(f"{data['error'].get('code')}: {data['error'].get('info')}")
        return data

    def get(self, **params) -> dict:
        # The unique requestid stops Commons from answering with an old cached response.
        query = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2",
                                        "requestid": uuid.uuid4().hex})
        return self._send(urllib.request.Request(f"{self.api}?{query}"))

    def post(self, chunk: bytes | None = None, **params) -> dict:
        """POST as multipart/form-data, with an optional file chunk."""
        boundary = uuid.uuid4().hex
        body = bytearray()
        for name, value in {**params, "format": "json", "formatversion": "2"}.items():
            body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n'
                     f"Content-Type: text/plain; charset=UTF-8\r\n\r\n{value}\r\n").encode("utf-8")
        if chunk is not None:
            body += (f'--{boundary}\r\nContent-Disposition: form-data; name="chunk"; filename="chunk.jpg"\r\n'
                     "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
            body += chunk + b"\r\n"
        body += f"--{boundary}--\r\n".encode("utf-8")
        return self._send(urllib.request.Request(
            self.api, data=bytes(body), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}))

    def login(self, name: str, password: str) -> None:
        token = self.get(action="query", meta="tokens", type="login")["query"]["tokens"]["logintoken"]
        result = self.post(action="login", lgname=name, lgpassword=password, lgtoken=token)["login"]
        if result["result"] != "Success":
            raise UploadError(f"login failed: {result.get('reason', result['result'])}")
        query = self.get(action="query", meta="userinfo|tokens", uiprop="rights", type="csrf")["query"]
        user = query["userinfo"]
        if user["name"] != ACCOUNT:
            raise UploadError(f"logged in as {user['name']}, expected {ACCOUNT}")
        missing = [grant for right, grant in self.grants.items() if right not in user["rights"]]
        if missing:
            raise UploadError(f"tick these grants for the bot password: {', '.join(missing)}")
        self.token = query["tokens"]["csrftoken"]

    def file_info(self, name: str) -> dict | None:
        """Image info (plus the page id) of a file on Commons, or None if there is no such page."""
        page = self.get(action="query", titles=f"File:{name}", prop="imageinfo",
                        iiprop="sha1|size|url", iiurlwidth=THUMB_WIDTH)["query"]["pages"][0]
        if page.get("missing"):
            return None
        return {**page.get("imageinfo", [{}])[0], "pageid": page["pageid"]}

    def caption(self, pageid: int) -> str | None:
        entity = self.get(action="wbgetentities", ids=f"M{pageid}", props="labels")["entities"][f"M{pageid}"]
        # Without labels the API returns an empty list instead of an object.
        return (entity.get("labels") or {}).get("en", {}).get("value")

    def set_caption(self, pageid: int, text: str) -> None:
        self.post(action="wbsetlabel", id=f"M{pageid}", language="en", value=text, token=self.token,
                  summary="English caption", **{"assert": "user"})
        if self.caption(pageid) != text:
            raise UploadError(f"caption of M{pageid} could not be verified, check it on Commons")

    def statements(self, pageid: int) -> dict[str, list[dict]]:
        entity = self.get(action="wbgetentities", ids=f"M{pageid}", props="claims")["entities"][f"M{pageid}"]
        return entity.get("statements") or {}

    def add_statements(self, pageid: int, claims: list[dict]) -> None:
        self.post(action="wbeditentity", id=f"M{pageid}", data=json.dumps({"claims": claims}), token=self.token,
                  summary="Structured data: licence, creators, date, depicts", **{"assert": "user"})
        missing, other = compare_statements(claims, self.statements(pageid))
        if missing or other:
            raise UploadError(f"structured data of M{pageid} could not be verified, check it on Commons")

    def upload(self, path: Path, name: str, text: str, comment: str) -> None:
        size = path.stat().st_size
        common = {"action": "upload", "assert": "user", "filename": name, "token": self.token}
        key, offset = None, 0
        with open(path, "rb") as f:
            while offset < size:
                chunk = f.read(CHUNK)
                extra = {"filekey": key} if key else {}
                result = self.post(chunk, **common, **extra, stash="1", filesize=size, offset=offset)["upload"]
                offset += len(chunk)
                expected = "Continue" if offset < size else "Success"
                if result.get("result") != expected or "filekey" not in result:
                    raise UploadError(f"chunk ending at byte {offset} not accepted: {json.dumps(result)}")
                key = result["filekey"]
                print(f"    sent {offset / 1e6:.1f} of {size / 1e6:.1f} MB")
        result = self.post(**common, filekey=key, text=text, comment=comment)["upload"]
        if result.get("result") != "Success":
            raise UploadError(f"not published: {json.dumps(result)}")


def stored_credential(target: str) -> tuple[str, str] | None:
    """(user name, password) of a generic credential in Windows Credential Manager, or None."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class Credential(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.c_void_p),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR)]

    api = ctypes.WinDLL("advapi32")
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(ctypes.POINTER(Credential))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    found = ctypes.POINTER(Credential)()
    if not api.CredReadW(target, 1, 0, ctypes.byref(found)):  # 1 = CRED_TYPE_GENERIC
        return None
    try:
        c = found.contents
        blob = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize) if c.CredentialBlobSize else b""
        return (c.UserName or "").strip(), blob.decode("utf-16-le").strip()
    finally:
        api.CredFree(found)


def credentials() -> tuple[str, str]:
    stored = stored_credential(CREDENTIAL)
    if stored:
        if not stored[0].startswith(f"{ACCOUNT}@") or not stored[1]:
            raise UploadError(f"the Windows credential {CREDENTIAL} needs the user name {ACCOUNT}@<bot name> "
                              "and a password")
        print(f"Using the Windows credential {CREDENTIAL} ({stored[0]}).")
        return stored
    bot = input(f"Bot name (the part after '{ACCOUNT}@'): ").strip()
    return f"{ACCOUNT}@{bot.split('@')[-1]}", getpass.getpass("Bot password (hidden): ").strip()


def statement_key(claim: dict) -> tuple:
    """What a statement says, without ids and hashes, for comparing."""
    def value(snak: dict):
        v = snak.get("datavalue", {}).get("value")
        return (v.get("id") or v.get("text") or (v.get("time"), v.get("precision"))) if isinstance(v, dict) else v
    qualifiers = [(p, value(s)) for p, snaks in (claim.get("qualifiers") or {}).items() for s in snaks]
    return claim["mainsnak"]["snaktype"], value(claim["mainsnak"]), tuple(sorted(qualifiers, key=repr))


def compare_statements(planned: list[dict], current: dict[str, list[dict]]) -> tuple[list[dict], list[str]]:
    """(statements to add, properties that already have other values on Commons)."""
    missing, other = [], []
    for claim in planned:
        prop = claim["mainsnak"]["property"]
        if not current.get(prop):
            missing.append(claim)
        elif statement_key(claim) not in [statement_key(c) for c in current[prop]] and prop not in other:
            other.append(prop)
    return missing, other


def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def thumbnail_status(url: str) -> str:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as resp:
            return "ok" if resp.headers.get_content_type().startswith("image/") else "not an image"
    except (urllib.error.URLError, TimeoutError) as e:
        return f"FAILED ({e})"


def select_rows(only: str) -> list[dict]:
    with open(UPLOAD_CSV, newline="", encoding="utf-8") as f:
        by_id = {r["local_id"]: r for r in csv.DictReader(f)}
    ids = list(dict.fromkeys(i.strip() for i in only.split(",") if i.strip()))
    unknown = [i for i in ids if i not in by_id]
    if unknown or not ids:
        raise UploadError(f"unknown issue id: {', '.join(unknown) or '(none given)'}")
    rows = [by_id[i] for i in ids]
    for r in rows:
        if r["warnings"]:
            raise UploadError(f"{r['local_id']} has warnings: {r['warnings']}")
        path = REPO / r["local_file"]
        if not path.is_file() or sha1_of(path) != r["sha1"]:
            raise UploadError(f"{r['local_id']}: local file missing or changed, rerun make_commons_upload.py")
    return rows


def properties(claims: list[dict]) -> str:
    return ", ".join(dict.fromkeys(c["mainsnak"]["property"] for c in claims))


def run(only: str, do_upload: bool) -> None:
    rows = select_rows(only)
    site = Commons()
    if do_upload:
        print(f"Uploading {len(rows)} file(s) to Wikimedia Commons as {ACCOUNT}.")
        site.login(*credentials())

    for r in rows:
        name = r["commons_file_name"]
        print(f"\n{r['local_id']}  {name}  ({int(r['size_bytes']) / 1e6:.1f} MB)")
        info = site.file_info(name)
        if info is not None and info.get("sha1") != r["sha1"]:
            raise UploadError(f"File:{name} exists on Commons with other content")
        if info is None and not do_upload:
            print(f"  [dry run] would upload with comment: {r['upload_comment']}")
            print(f"  [dry run] would add caption: {r['caption']}")
            print(f"  [dry run] would add structured data: {properties(json.loads(r['structured_data']))}\n")
            print(r["wikitext"])
            continue
        if info is None:
            site.upload(REPO / r["local_file"], name, r["wikitext"], r["upload_comment"])
            for _ in range(6):
                info = site.file_info(name)
                if info:
                    break
                time.sleep(5)
            if not info or info.get("sha1") != r["sha1"]:
                raise UploadError(f"File:{name} was published but could not be verified, check it on Commons")
            print("  uploaded, content verified")
        else:
            print("  already on Commons, not uploaded again")
        current = site.caption(info["pageid"])
        if current == r["caption"]:
            print(f"  caption already set: {current}")
        elif current:
            print(f"  NOTE: other caption on Commons, left alone: {current}")
        elif do_upload:
            site.set_caption(info["pageid"], r["caption"])
            print(f"  caption added: {r['caption']}")
        else:
            print(f"  [dry run] would add caption: {r['caption']}")
        missing, other = compare_statements(json.loads(r["structured_data"]), site.statements(info["pageid"]))
        if other:
            print(f"  NOTE: other structured data on Commons, left alone: {', '.join(other)}")
        if missing and do_upload:
            site.add_statements(info["pageid"], missing)
            print(f"  structured data added: {properties(missing)}")
        elif missing:
            print(f"  [dry run] would add structured data: {properties(missing)}")
        elif not other:
            print("  structured data already set")
        print(f"  page:      {info['descriptionurl']}")
        print(f"  thumbnail: {thumbnail_status(info['thumburl']) if info.get('thumburl') else 'none offered'}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", required=True, metavar="MI002,MI042", help="issue ids to upload, comma separated")
    ap.add_argument("--upload", action="store_true", help="really upload and add captions and structured data (default: dry run)")
    args = ap.parse_args()
    try:
        run(args.only, args.upload)
    except (UploadError, urllib.error.URLError, TimeoutError) as e:
        print(f"STOPPED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
