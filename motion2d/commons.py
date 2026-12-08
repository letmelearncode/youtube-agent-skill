"""Fetch the Wikimedia Commons photos a scene lists, with their licences (spec §4.3, phase 4).

film/photos.json lists them:

    [{"file": "File:Tata Steel Jamshedpur.jpg", "as": "jamshedpur.jpg", "width": 1600}]

`prepare` downloads each into film/images/<as> (once: a file already there with the recorded
SHA-256 is kept), refuses any licence outside the free ones below, records what it fetched in
film/images/commons.json, and writes the attribution lines into film/credits.md between two
marker lines, so the description's credits block carries them. Nothing is AI-made: these are real
photographs under free licences, credited.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
UA = "motion2d-prepare/1.0 (educational video pipeline; https://commons.wikimedia.org/wiki/Commons:API)"
FREE = ("cc0", "public domain", "pd", "cc by", "cc-by", "cc by-sa", "cc-by-sa")
BEGIN, END = "<!-- commons:begin -->", "<!-- commons:end -->"


class CommonsError(RuntimeError):
    pass


def _get(url: str, opener=urllib.request.urlopen) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener(req, timeout=60) as r:
        return r.read()


def _plain(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def info(title: str, width: int = 1600, opener=urllib.request.urlopen) -> dict:
    """The file's download URL (scaled to `width`), licence, author and page, from the Commons API."""
    if not title.startswith("File:"):
        title = f"File:{title}"
    q = urllib.parse.urlencode({"action": "query", "titles": title, "prop": "imageinfo", "format": "json",
                                "iiprop": "url|extmetadata|sha1", "iiurlwidth": int(width)})
    doc = json.loads(_get(f"{API}?{q}", opener))
    pages = list(doc.get("query", {}).get("pages", {}).values())
    if not pages or "imageinfo" not in pages[0]:
        raise CommonsError(f"{title}: not found on Commons")
    ii = pages[0]["imageinfo"][0]
    meta = ii.get("extmetadata", {})
    lic = _plain(meta.get("LicenseShortName", {}).get("value", ""))
    return {"title": title, "url": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl", ""),
            "license": lic, "license_url": _plain(meta.get("LicenseUrl", {}).get("value", "")),
            "author": _plain(meta.get("Artist", {}).get("value", "")) or "unknown author"}


def free(license_name: str) -> bool:
    low = license_name.lower()
    if "nc" in re.findall(r"[a-z]+", low) or "nd" in re.findall(r"[a-z]+", low):
        return False
    return any(low.startswith(f) or f in low for f in FREE)


def credit_line(rec: dict) -> str:
    return f"- {rec['title'][5:]}: {rec['author']}, {rec['license']}, via Wikimedia Commons ({rec['page']})"


def fetch(project: Path, opener=urllib.request.urlopen, log=print) -> list[dict]:
    project = Path(project)
    listing = project / "photos.json"
    if not listing.is_file():
        return []
    try:
        wanted = json.loads(listing.read_text())
    except ValueError as e:
        raise CommonsError(f"{listing} is not valid JSON: {e}") from None
    if not isinstance(wanted, list):
        raise CommonsError(f"{listing} must be a list of {{file, as}}")
    images = project / "images"
    images.mkdir(exist_ok=True)
    ledger_path = images / "commons.json"
    ledger = {r["as"]: r for r in json.loads(ledger_path.read_text())} if ledger_path.is_file() else {}
    out = []
    for item in wanted:
        name = item.get("as") or ""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(jpg|jpeg|png|webp)", name):
            raise CommonsError(f"photos.json: 'as' must be a plain image file name, got {name!r}")
        dest = images / name
        known = ledger.get(name)
        if known and dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == known.get("sha256") \
                and known.get("title") == ("File:" + item["file"].removeprefix("File:")):
            out.append(known)
            continue
        rec = info(item["file"], int(item.get("width", 1600)), opener)
        if not free(rec["license"]):
            raise CommonsError(f"{rec['title']}: licence {rec['license']!r} is not free enough "
                               "(CC0, public domain, CC BY or CC BY-SA only)")
        data = _get(rec["url"], opener)
        dest.write_bytes(data)
        rec.update({"as": name, "sha256": hashlib.sha256(data).hexdigest()})
        out.append(rec)
        log(f"commons: {rec['title']} -> images/{name} ({rec['license']})")
    ledger_path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    _write_credits(project / "credits.md", out)
    return out


def _write_credits(path: Path, recs: list[dict]) -> None:
    block = "\n".join([BEGIN, "Photos:", *(credit_line(r) for r in recs), END]) if recs else ""
    text = path.read_text() if path.is_file() else ""
    if BEGIN in text and END in text:
        head, rest = text.split(BEGIN, 1)
        tail = rest.split(END, 1)[1]
        text = head + block + tail
    elif block:
        text = (text.rstrip() + "\n\n" if text.strip() else "") + block + "\n"
    path.write_text(text)
