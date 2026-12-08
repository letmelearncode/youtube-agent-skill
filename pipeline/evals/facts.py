"""Facts eval: does every number a sourced script line shows appear on the page it cites?

For each script.json line with "sources", the numbers in its "text" (what the narrator says,
written as digits) and "typed" (what goes on screen) are looked for in the cited pages' text.
A number is found when some cited page has the same value:

- commas and Indian grouping are ignored (200,000 = 2,00,000 = 200000);
- a rounded number matches the page's precise one (79% matches 79.3%, not 79.6%);
- a number written with a scale matches the same value in another scale (13 million =
  1.3 crore; 10M = 10 million);
- a number marked approximate ("about", "around", "nearly", "~", "over", "under", "<", ">",
  a trailing "+") matches a page value within 10%.

The score is the share of numbers found, over lines whose sources could be read. A line whose
sources could not be fetched is "unverified", listed, and left out of the score, so a blocked
site never passes or fails a line silently. Numbers in "spoken" are not checked: they are the
same numbers written out in words.

This is a check that the number is on the page, not that the page supports the sentence: a
page that mentions "79" in another context still counts. It narrows what a person must read;
it does not replace reading.

Pages are fetched once and cached under <episode>/reports/evals/sources/, keyed by source id
and URL, so a re-run is offline and a changed URL is fetched again. Some sites refuse automated
fetches (Business Standard answers 403); save such a page's text by hand as
reports/evals/sources/<id>.txt (e.g. S5.txt) and it is used instead.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from pipeline.sources import Source, parse_sources

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 " \
             "(KHTML, like Gecko) Version/17.0 Safari/605.1.15"
APPROX_TOL = 0.10
SCALES = {
    "thousand": 1e3, "k": 1e3,
    "lakh": 1e5, "lakhs": 1e5, "lac": 1e5,
    "million": 1e6, "mn": 1e6, "m": 1e6, "millions": 1e6,
    "crore": 1e7, "crores": 1e7, "cr": 1e7,
    "billion": 1e9, "bn": 1e9, "b": 1e9, "billions": 1e9,
}
APPROX_WORDS = ("about", "around", "nearly", "almost", "roughly", "over", "under", "more than",
                "less than", "approximately", "some", "~", "<", ">", "≈")

# a number not glued to a letter on its left (Q2, FY27 and S1 are labels, not numbers)
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?P<num>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<plus>\+)?"
    r"(?:\s*(?P<scale>thousand|lakhs?|lac|millions?|mn|crores?|cr|billions?|bn|[kmb])\b)?"
    r"(?P<plus2>\+)?",
    re.IGNORECASE)


@dataclass(frozen=True)
class Number:
    raw: str          # as written, e.g. "20,940" or "79.3"
    value: float      # the number itself, commas removed
    decimals: int     # digits after the point, for rounding
    scale: float      # 1, or the multiplier of a following scale word
    approx: bool

    @property
    def scaled(self) -> float:
        return self.value * self.scale


def numbers_in(text: str) -> list[Number]:
    """The numbers in a piece of text, with their scale words and approximation marks."""
    out = []
    for m in _NUM_RE.finditer(text or ""):
        raw = m["num"]
        digits = raw.replace(",", "")
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        scale_word = (m["scale"] or "").lower()
        scale = SCALES.get(scale_word, 1.0)
        before = text[max(0, m.start() - 14):m.start()].lower()
        approx = bool(m["plus"] or m["plus2"]) or any(before.rstrip().endswith(w) for w in APPROX_WORDS)
        out.append(Number(raw, float(digits), decimals, scale, approx))
    return out


def _rounds_to(page: float, line: Number) -> bool:
    return round(page, line.decimals) == round(line.value, line.decimals)


def number_found(n: Number, page_numbers: list[Number]) -> bool:
    """Whether a script number matches any number on the page (see module docstring)."""
    for p in page_numbers:
        if n.approx:
            for a, b in ((n.value, p.value), (n.scaled, p.scaled)):
                if b and abs(a - b) / b <= APPROX_TOL:
                    return True
            continue
        if _rounds_to(p.value, n):
            return True
        if n.scale != 1.0 or p.scale != 1.0:
            # compare at the line's precision, in the line's unit
            if round(p.scaled / n.scale, n.decimals) == round(n.value, n.decimals):
                return True
    return False


# ---------------------------------------------------------------- reading pages
class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def html_to_text(page: str) -> str:
    p = _TextExtractor()
    p.feed(page)
    return html.unescape(" ".join(" ".join(p.parts).split()))


_JXA_PDF = ("ObjC.import('PDFKit');function run(argv){var d=$.PDFDocument.alloc."
            "initWithURL($.NSURL.fileURLWithPath(argv[0]));return d?d.string.js:'';}")


def pdf_to_text(path: Path) -> str:
    """Text of a PDF: pypdf when installed, else macOS PDFKit through osascript."""
    try:
        from pypdf import PdfReader  # type: ignore
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    except ImportError:
        pass
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", _JXA_PDF, str(path)],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError(f"PDF text extraction failed: {r.stderr.strip()[:200]}")
    return r.stdout


def cache_paths(cache: Path, src: Source) -> tuple[Path, Path]:
    key = hashlib.sha1(src.url.encode()).hexdigest()[:10]
    return cache / f"{src.id}-{key}.txt", cache / f"{src.id}-{key}.json"


def fetch_text(src: Source, cache: Path, offline: bool = False, get=None) -> tuple[str | None, str]:
    """(page text, status) for one source, from the cache or the web.

    status is "manual" (a page saved by hand as <cache>/<id>.txt, for sites that refuse
    automated fetches), "cached", "fetched", or why it could not be read. get(url) -> (bytes, content
    type) replaces the HTTP fetch in tests."""
    manual = cache / f"{src.id}.txt"
    if manual.is_file():
        return manual.read_text(), "manual"
    text_path, meta_path = cache_paths(cache, src)
    if text_path.is_file():
        return text_path.read_text(), "cached"
    if offline:
        return None, "not cached (offline)"
    if get is None:
        get = _http_get
    try:
        body, ctype = get(src.url)
    except Exception as e:  # network errors, 4xx/5xx: report, never crash the run
        return None, f"fetch failed: {str(e)[:160]}"
    try:
        if body[:5] == b"%PDF-" or "pdf" in (ctype or "").lower():
            cache.mkdir(parents=True, exist_ok=True)
            pdf = cache / (text_path.stem + ".pdf")
            pdf.write_bytes(body)
            text = pdf_to_text(pdf)
            pdf.unlink()
        else:
            text = html_to_text(body.decode("utf-8", errors="replace"))
    except Exception as e:
        return None, f"could not read: {str(e)[:160]}"
    if len(text.strip()) < 200:
        return None, "page had almost no text (blocked, or a script-only page)"
    cache.mkdir(parents=True, exist_ok=True)
    text_path.write_text(text)
    meta_path.write_text(json.dumps({"id": src.id, "url": src.url, "content_type": ctype,
                                     "fetched_at": datetime.now(timezone.utc).isoformat(),
                                     "chars": len(text)}, indent=2))
    return text, "fetched"


def _http_get(url: str) -> tuple[bytes, str]:
    import requests
    r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"},
                     timeout=60)
    r.raise_for_status()
    return r.content, r.headers.get("Content-Type", "")


# ---------------------------------------------------------------- the eval
@dataclass
class LineResult:
    id: int
    sources: list[str]
    numbers: list[str]
    missing: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)   # sources that could not be read
    status: str = "ok"                                     # ok | mismatch | unverified

    @property
    def score(self) -> float | None:
        if self.status == "unverified" or not self.numbers:
            return None
        return round(1 - len(self.missing) / len(self.numbers), 3)


def check_lines(script: dict, page_text: dict[str, str | None]) -> list[LineResult]:
    """Per-line results, given each source id's page text (None when it could not be read)."""
    page_nums = {sid: numbers_in(t) for sid, t in page_text.items() if t}
    results = []
    for take in script.get("takes", []):
        for line in take.get("lines", []):
            cited = line.get("sources") or []
            if not cited:
                continue
            nums: list[Number] = []
            seen = set()
            for f in ("text", "typed"):
                for n in numbers_in(str(line.get(f) or "")):
                    key = (n.value, n.scale)
                    if key not in seen:
                        seen.add(key)
                        nums.append(n)
            if not nums:
                continue
            readable = [s for s in cited if page_nums.get(s)]
            res = LineResult(line.get("id"), list(cited), [n.raw + (" (approx)" if n.approx else "")
                                                           for n in nums],
                             unverified=[s for s in cited if s not in readable])
            if not readable:
                res.status = "unverified"
                results.append(res)
                continue
            pool = [p for s in readable for p in page_nums[s]]
            res.missing = [n.raw for n in nums if not number_found(n, pool)]
            res.status = "mismatch" if res.missing else "ok"
            results.append(res)
    return results


def run(folder: Path, offline: bool = False, get=None) -> dict:
    """The facts eval for an episode folder, as a JSON-ready dict."""
    sources = parse_sources((folder / "sources.md").read_text())
    script = json.loads((folder / "script.json").read_text())
    cache = folder / "reports" / "evals" / "sources"
    cited = sorted({s for t in script.get("takes", []) for l in t.get("lines", [])
                    for s in (l.get("sources") or []) if s in sources})
    page_text, fetch = {}, {}
    for sid in cited:
        page_text[sid], fetch[sid] = fetch_text(sources[sid], cache, offline, get)
    lines = check_lines(script, page_text)
    checked = [l for l in lines if l.status != "unverified"]
    total = sum(len(l.numbers) for l in checked)
    found = total - sum(len(l.missing) for l in checked)
    return {
        "score": round(100 * found / total, 1) if total else None,
        "numbers_checked": total,
        "numbers_found": found,
        "lines_checked": len(checked),
        "lines_unverified": [l.id for l in lines if l.status == "unverified"],
        "mismatches": [{"line": l.id, "missing": l.missing, "sources": l.sources}
                       for l in lines if l.status == "mismatch"],
        "sources": fetch,
        "lines": [dict(asdict(l), score=l.score) for l in lines],
    }
