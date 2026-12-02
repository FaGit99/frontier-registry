#!/usr/bin/env python3
"""frontier-crawler: reference crawler for the Frontier Registry.

Step 1  crawl   Search PubMed, scan abstracts for sentences that signal an open question,
                write DRAFT records to drafts/ (not submittable yet).
Step 2  (you)   Open each draft. Read the source. Write "question", "statement" and
                "context.abstract" in your OWN words, check tier and the OpenAlex area,
                delete drafts that are not real open questions.
Step 3  promote Strip helper fields, validate, and move the record into records/questions/.

Rules built in:
  * PubMed E-utilities only (https://eutils.ncbi.nlm.nih.gov). Max 3 requests/s without an
    NCBI API key, 10/s with one (NCBI usage guidelines). tool= and email= are sent with every request.
  * Abstracts are not openly licensed in general: records are 'pointer-only' and the matched
    sentence is kept only as a local hint ("_hint"), which promote removes before submission.

Examples:
  python tools/frontier_crawler.py crawl --query "anesthesia[MeSH] AND machine learning" \
      --domain anaes --max 50 --contributor FaGit99 --email you@example.org
  python tools/frontier_crawler.py promote drafts/q-anaes-pmid12345678-2.json --method human
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openalex import context_from_openalex  # noqa: E402

TOOL_NAME = "frontier-crawler 0.1"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "drafts"

# Phrases that commonly mark an unresolved question in an abstract. Matches are candidates only.
GAP_CUES = [
    r"remains? (?:unclear|uncertain|unknown|controversial|to be (?:determined|established|elucidated))",
    r"(?:is|are) (?:still )?(?:unclear|unknown|lacking|poorly understood|not well understood)",
    r"(?:further|more|additional|future|larger) (?:research|studies|study|trials|trial|investigations?|work|validation)\b[^.;]{0,100}\b(?:is|are)\s+(?:still\s+)?(?:needed|required|warranted|necessary)",
    r"(?:is|are) not (?:currently |yet )?(?:possible|known|established|clear)",
    r"(?:evidence|data|research|knowledge) (?:is|are|remains?) (?:still )?(?:limited|scarce|sparse|insufficient|conflicting)",
    r"warrants? further (?:research|study|investigation)",
    r"(?:knowledge|evidence|research) gaps?",
    r"(?:has|have) not (?:yet )?been (?:established|determined|studied|investigated)",
    r"little is known",
    r"no consensus",
]
GAP_RE = re.compile("|".join(GAP_CUES), re.IGNORECASE)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


class RateLimiter:
    def __init__(self, per_second: float):
        self.interval = 1.0 / per_second
        self.last = 0.0

    def wait(self) -> None:
        delay = self.last + self.interval - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()


def eutils_get(endpoint: str, params: dict, limiter: RateLimiter, common: dict) -> requests.Response:
    limiter.wait()
    resp = requests.get(EUTILS + endpoint, params={**common, **params}, timeout=60,
                        headers={"User-Agent": TOOL_NAME})
    resp.raise_for_status()
    return resp


def find_gap_sentences(abstract: str) -> list:
    """Return (sentence_number, sentence) pairs that contain a gap cue. Numbers start at 1."""
    sentences = SENT_SPLIT.split(" ".join(abstract.split()))
    return [(i, s) for i, s in enumerate(sentences, 1) if GAP_RE.search(s)]


def parse_articles(xml_text: str) -> list:
    """Return dicts with pmid, title, abstract from a PubMed efetch XML response."""
    out = []
    root = ET.fromstring(xml_text)
    for art in root.iter("PubmedArticle"):
        pmid = art.findtext(".//MedlineCitation/PMID")
        title = "".join(art.find(".//ArticleTitle").itertext()) if art.find(".//ArticleTitle") is not None else ""
        parts = ["".join(a.itertext()) for a in art.findall(".//Abstract/AbstractText")]
        if pmid and parts:
            out.append({"pmid": pmid, "title": title.strip(), "abstract": " ".join(parts)})
    return out


def draft_context(article: dict, sent_no: int, today: str) -> dict:
    """Levels 1-3 from OpenAlex, level 4 from the match; the abstract is left for the contributor."""
    ident = f"PMID:{article['pmid']}"
    try:
        ctx = context_from_openalex(ident, today)
    except Exception as exc:  # OpenAlex unreachable or no topic: contributor fills area by hand
        print(f"  OpenAlex lookup failed for {ident} ({exc}); fill context.area by hand")
        ctx = {
            "area": {"domain": "", "field": "", "subfield": "", "assigned_by": "contributor"},
            "related_areas": [],
            "document": {"identifier": ident, "title": article["title"], "year": 0,
                         "licence": "pointer-only", "retrieved": today},
        }
    ctx["section"] = f"Abstract, sentence {sent_no}"
    ctx["abstract"] = ""
    return ctx


def make_draft(article: dict, sent_no: int, sentence: str, domain: str, contributor: str, today: str) -> dict:
    return {
        "schema_version": "0.2",
        "id": f"q-{domain}-pmid{article['pmid']}-{sent_no}",
        "type": "question",
        "domain": [domain],
        "question": "",
        "tier": 0,
        "status": "proposed",
        "context": draft_context(article, sent_no, today),
        "statement": "",
        "provenance": {"method": "automated", "contributor": contributor, "tool": TOOL_NAME},
        "created": today,
        "_hint": {
            "title": article["title"],
            "matched_sentence": sentence,
            "todo": "Write 'question', 'statement' and 'context.abstract' in your own words, check tier and "
                    "context.area, then run promote. "
                    "Delete this draft if it is not a genuine open question.",
        },
    }


def cmd_crawl(args) -> int:
    api_key = args.api_key or os.environ.get("NCBI_API_KEY")
    limiter = RateLimiter(10 if api_key else 3)
    common = {"tool": "frontier-crawler", "email": args.email}
    if api_key:
        common["api_key"] = api_key
    today = dt.date.today().isoformat()

    ids = eutils_get("esearch.fcgi", {"db": "pubmed", "term": args.query, "retmax": args.max,
                                       "retmode": "json", "sort": "relevance"}, limiter, common).json()
    pmids = ids.get("esearchresult", {}).get("idlist", [])
    print(f"{len(pmids)} PubMed records for query")
    DRAFTS.mkdir(exist_ok=True)
    existing = {p.stem for p in (ROOT / "records").rglob("*.json")}
    written = 0
    for start in range(0, len(pmids), 100):
        batch = pmids[start:start + 100]
        xml_text = eutils_get("efetch.fcgi", {"db": "pubmed", "id": ",".join(batch), "rettype": "abstract",
                                               "retmode": "xml"}, limiter, common).text
        for art in parse_articles(xml_text):
            for sent_no, sentence in find_gap_sentences(art["abstract"]):
                draft = make_draft(art, sent_no, sentence, args.domain, args.contributor, today)
                path = DRAFTS / f"{draft['id']}.json"
                if draft["id"] in existing or path.exists():
                    continue
                path.write_text(json.dumps(draft, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                written += 1
    print(f"{written} draft(s) written to drafts/. Next: edit them, then run promote.")
    return 0


def cmd_promote(args) -> int:
    src = Path(args.draft)
    rec = json.loads(src.read_text(encoding="utf-8"))
    rec.pop("_hint", None)
    rec["provenance"]["method"] = args.method
    if args.model:
        rec["provenance"]["model"] = args.model
    missing = [k for k in ("question", "statement") if not rec.get(k, "").strip()]
    if not rec.get("context", {}).get("abstract", "").strip():
        missing.append("context.abstract")
    if missing:
        print(f"Not promoted: fill in {', '.join(missing)} first (in your own words).")
        return 1
    dest = ROOT / "records" / "questions" / f"{rec['id']}.json"
    dest.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "validate.py"), "--added", str(dest)],
                            capture_output=True, text=True)
    if result.returncode != 0:
        dest.unlink()
        print(result.stdout)
        print("Not promoted: fix the errors above in the draft and try again.")
        return 1
    src.unlink()
    print(f"Promoted to {dest.relative_to(ROOT)}. Commit it and open a pull request.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crawl", help="search PubMed and write draft records")
    c.add_argument("--query", required=True, help="PubMed query string")
    c.add_argument("--domain", required=True, help="domain short code, e.g. anaes")
    c.add_argument("--max", type=int, default=50, help="maximum PubMed records to scan")
    c.add_argument("--contributor", required=True, help="your GitHub username")
    c.add_argument("--email", required=True, help="contact email sent to NCBI (their guideline)")
    c.add_argument("--api-key", help="NCBI API key (or set NCBI_API_KEY)")
    c.set_defaults(func=cmd_crawl)
    p = sub.add_parser("promote", help="finalise a draft into records/questions/")
    p.add_argument("draft")
    p.add_argument("--method", required=True, choices=["human", "ai-assisted", "automated"],
                   help="how question/statement were written")
    p.add_argument("--model", help="model name and version, if AI helped")
    p.set_defaults(func=cmd_promote)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
