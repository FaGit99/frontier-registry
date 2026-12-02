#!/usr/bin/env python3
"""frontier-ai-extract: let an AI read a paper and propose open-question records.

  fetch  ID              Download the paper's text from a permitted source into drafts/ (local only).
                         For AI agents that do the extraction themselves (see AGENTS.md).
  run    ID              fetch + ask the configured AI model + build records. Needs an API key.
  build  --input FILE    Build records from AI output written by any AI (format: tools/ai_prompt.md),
         --source FILE   checked against the text that `fetch` saved.

Every candidate question is checked before it becomes a record:
  * grounded: its anchor_text must appear in the paper (catches invented questions);
  * own words: no field may share 8 or more consecutive words with the paper;
  * format: lengths and fields as required by schema/record.schema.json;
  * not a duplicate of an existing question (same word-overlap test as validate.py).
Records are written with provenance.method "automated" and status "proposed". They count as
unverified until a person adds a verification (see CONTRIBUTING.md).

Where the text comes from (only routes whose terms allow automated access):
  * PubMed Central Open Access Subset: full text through the BioC API (a PMC-designated service);
  * otherwise the abstract: PubMed E-utilities, arXiv API, or OpenAlex;
  * or a file the contributor supplies (--text-file), e.g. a paper they have the right to use.
The text is sent to the AI model and kept in drafts/ on your machine. It is never committed.

AI model (for `run`), from options or environment variables:
  FRONTIER_AI_PROVIDER   anthropic (default) or openai (any OpenAI-compatible API)
  FRONTIER_AI_MODEL      model name; default for anthropic: claude-sonnet-5-5
  FRONTIER_AI_API_KEY    API key (falls back to ANTHROPIC_API_KEY or OPENAI_API_KEY)
  FRONTIER_AI_BASE_URL   for openai: base URL, default https://api.openai.com/v1

Examples:
  python tools/ai_extract.py run PMID:39322472 --domain anaes --contributor YOUR_GITHUB_NAME --email you@example.org
  python tools/ai_extract.py fetch arXiv:2512.23455 --email you@example.org
  python tools/ai_extract.py build --input my_ai_output.json --source drafts/source-arxiv2512-23455.json \
      --domain phys --contributor YOUR_GITHUB_NAME --tool "Claude Code" --model "claude-opus-5-5"
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from openalex import LICENCE_MAP, context_from_openalex  # noqa: E402
from validate import DUPLICATE_THRESHOLD, jaccard, tokens  # noqa: E402

TOOL_NAME = "frontier-ai-extract 0.1"
ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "drafts"
PROMPT_FILE = Path(__file__).resolve().parent / "ai_prompt.md"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
BIOC = "https://www.ncbi.nlm.nih.gov/research/bionlp/RESTful/pmcoa.cgi/BioC_json/{}/unicode"
ARXIV = "https://export.arxiv.org/api/query"
OPENALEX = "https://api.openalex.org/works/"
USER_AGENT = f"{TOOL_NAME} (+https://github.com/FaGit99/frontier-registry)"

MAX_QUESTIONS_CAP = 10
MAX_SOURCE_CHARS = 150_000            # about 40k tokens; longer papers are cut (Discussion is kept first)
COPY_RUN = 8                          # consecutive shared words that count as copying
SKIP_SECTIONS = {"REF", "AUTH_CONT", "ACK_FUND", "COMP_INT", "SUPPL", "TABLE", "FIG", "TITLE", "REVIEW_INFO"}
SECTION_PRIORITY = ["DISCUSS", "CONCL", "ABSTRACT", "RESULTS", "INTRO", "METHODS", "CASE", "APPENDIX"]
DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5"}
BIOC_LICENCES = {"CC0": "CC0", "CC BY": "CC-BY", "CC BY-SA": "CC-BY-SA", "CC BY-NC": "CC-BY-NC",
                 "CC BY-NC-SA": "CC-BY-NC-SA", "CC BY-NC-ND": "CC-BY-NC-ND", "CC BY-ND": "CC-BY-ND"}


class ExtractError(Exception):
    """A problem the contributor can act on; printed without a traceback."""


# ---------------------------------------------------------------- identifiers

def normalise_identifier(raw: str) -> str:
    """Accept common spellings and return the schema form (PMID:…, PMCID:PMC…, DOI:10.…, arXiv:…)."""
    s = raw.strip()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "DOI:", s, flags=re.I)
    s = re.sub(r"^https?://(www\.)?arxiv\.org/(abs|pdf)/", "arXiv:", s, flags=re.I)
    s = re.sub(r"^https?://pubmed\.ncbi\.nlm\.nih\.gov/(\d+)/?$", r"PMID:\1", s, flags=re.I)
    s = re.sub(r"\.pdf$", "", s)
    m = re.fullmatch(r"(?i)pmid:\s*(\d+)", s) or re.fullmatch(r"(\d{1,9})", s)
    if m:
        return f"PMID:{m.group(1)}"
    m = re.fullmatch(r"(?i)(?:pmcid:\s*)?(pmc\d+)", s)
    if m:
        return f"PMCID:{m.group(1).upper()}"
    m = re.fullmatch(r"(?i)(?:doi:\s*)?(10\.\d{4,9}/\S+)", s)
    if m:
        return f"DOI:{m.group(1)}"
    m = re.fullmatch(r"(?i)(?:arxiv:\s*)?(\d{4}\.\d{4,5}(?:v\d+)?)", s)
    if m:
        return f"arXiv:{m.group(1)}"
    raise ExtractError(f"Unrecognised identifier '{raw}'. Use PMID:…, PMCID:PMC…, DOI:10.… or arXiv:….")


def slug(identifier: str) -> str:
    kind, _, value = identifier.partition(":")
    value = re.sub(r"v\d+$", "", value) if kind == "arXiv" else value
    return (kind.lower() + re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-"))[:48].strip("-")


# ---------------------------------------------------------------- fetching

def _get(url: str, params: dict | None = None, pause: float = 0.34) -> requests.Response:
    time.sleep(pause)  # stays under 3 requests/s for NCBI without a key
    r = requests.get(url, params=params, timeout=90, headers={"User-Agent": USER_AGENT})
    return r


def id_lookup(identifier: str, email: str) -> dict:
    """PMID/PMCID/DOI -> {'pmid':…, 'pmcid':…, 'doi':…} via PubMed E-utilities (empty if not in PubMed)."""
    kind, _, value = identifier.partition(":")
    common = {"tool": "frontier-ai-extract", "email": email, "retmode": "json"}
    if kind == "PMID":
        pmid = value
    elif kind in ("PMCID", "DOI"):
        term = f"{value}[pmcid]" if kind == "PMCID" else f"{value}[doi]"
        r = _get(EUTILS + "esearch.fcgi", {"db": "pubmed", "term": term, **common})
        ids = r.json().get("esearchresult", {}).get("idlist", []) if r.status_code == 200 else []
        if len(ids) != 1:
            return {"pmcid": value} if kind == "PMCID" else {}
        pmid = ids[0]
    else:
        return {}
    r = _get(EUTILS + "esummary.fcgi", {"db": "pubmed", "id": pmid, **common})
    if r.status_code != 200:
        return {"pmid": pmid}
    out = {"pmid": pmid}
    for a in r.json().get("result", {}).get(pmid, {}).get("articleids", []):
        if a.get("idtype") == "pmc" and a.get("value", "").startswith("PMC"):
            out["pmcid"] = a["value"]
        elif a.get("idtype") == "doi":
            out["doi"] = a["value"]
    return out


def fetch_bioc(pmcid: str) -> dict | None:
    """Full text of a PMC Open Access Subset article, or None if it is not in the subset."""
    r = _get(BIOC.format(pmcid))
    if r.status_code != 200 or not r.text.lstrip().startswith(("[", "{")):
        return None
    data = r.json()
    data = data[0] if isinstance(data, list) else data
    doc = data["documents"][0]
    passages, title = [], ""
    for p in doc["passages"]:
        sec = p.get("infons", {}).get("section_type", "")
        text = " ".join((p.get("text") or "").split())
        if sec == "TITLE" and not title and p.get("infons", {}).get("type") == "front":
            title = text
        if not text or sec in SKIP_SECTIONS or p.get("infons", {}).get("type", "").startswith(("title", "ref")):
            continue
        passages.append({"section": sec or "BODY", "text": text})
    lic = BIOC_LICENCES.get(doc.get("infons", {}).get("license", "").strip(), "pointer-only")
    return {"title": title, "passages": passages, "licence": lic, "origin": "pmc-oa-full-text"}


def fetch_pubmed_abstract(pmid: str, email: str) -> dict | None:
    r = _get(EUTILS + "efetch.fcgi", {"db": "pubmed", "id": pmid, "rettype": "abstract", "retmode": "xml",
                                       "tool": "frontier-ai-extract", "email": email})
    if r.status_code != 200:
        return None
    root = ET.fromstring(r.text)
    art = root.find(".//PubmedArticle")
    if art is None:
        return None
    title_el = art.find(".//ArticleTitle")
    passages = [{"section": "ABSTRACT" + (f" {a.get('Label')}" if a.get("Label") else ""),
                 "text": " ".join("".join(a.itertext()).split())}
                for a in art.findall(".//Abstract/AbstractText")]
    passages = [p for p in passages if p["text"]]
    if not passages:
        return None
    return {"title": " ".join("".join(title_el.itertext()).split()) if title_el is not None else "",
            "passages": passages, "licence": "pointer-only", "origin": "pubmed-abstract"}


def fetch_arxiv_abstract(arxiv_id: str) -> dict | None:
    r = _get(ARXIV, {"id_list": arxiv_id}, pause=3.0)  # arXiv asks for one request every 3 seconds
    if r.status_code != 200:
        return None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entry = ET.fromstring(r.text).find("a:entry", ns)
    if entry is None or entry.find("a:summary", ns) is None:
        return None
    return {"title": " ".join(entry.findtext("a:title", "", ns).split()),
            "passages": [{"section": "ABSTRACT", "text": " ".join(entry.findtext("a:summary", "", ns).split())}],
            "licence": "pointer-only", "origin": "arxiv-abstract"}


def fetch_openalex_abstract(identifier: str, email: str) -> dict | None:
    from openalex import openalex_key
    r = _get(OPENALEX + openalex_key(identifier), {"select": "title,abstract_inverted_index", "mailto": email},
             pause=0.2)
    if r.status_code != 200:
        return None
    w = r.json()
    inv = w.get("abstract_inverted_index") or {}
    if not inv:
        return None
    words = sorted((pos, word) for word, positions in inv.items() for pos in positions)
    return {"title": w.get("title") or "", "passages": [{"section": "ABSTRACT", "text": " ".join(x for _, x in words)}],
            "licence": "pointer-only", "origin": "openalex-abstract"}


def read_text_file(path: Path) -> list:
    """Split a contributor-supplied plain-text file into passages at blank lines."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return [{"section": "TEXT", "text": " ".join(b.split())} for b in re.split(r"\n\s*\n", text) if b.strip()]


def fetch_source(identifier: str, email: str, text_file: Path | None = None) -> dict:
    """Return {identifier, title, passages:[{id, section, text}], licence, origin, retrieved}."""
    ids = id_lookup(identifier, email)
    kind, _, value = identifier.partition(":")
    src = None
    if text_file:
        src = {"title": "", "passages": read_text_file(text_file), "licence": "pointer-only",
               "origin": "contributor-supplied-text"}
    pmcid = value if kind == "PMCID" else ids.get("pmcid")
    if src is None and pmcid:
        src = fetch_bioc(pmcid)
    pmid = value if kind == "PMID" else ids.get("pmid")
    if src is None and pmid:
        src = fetch_pubmed_abstract(pmid, email)
    if src is None and kind == "arXiv":
        src = fetch_arxiv_abstract(value)
    if src is None and kind in ("DOI", "PMID", "PMCID", "arXiv"):
        src = fetch_openalex_abstract(identifier, email)
    if src is None or not src["passages"]:
        raise ExtractError(f"No openly accessible text found for {identifier}. Supply the text with --text-file "
                           "if you have the right to use it.")
    # Prefer PMID as the record identifier when we know it: OpenAlex and PubMed both resolve it.
    record_id = f"PMID:{pmid}" if pmid else identifier
    passages = [{"id": f"P{i + 1}", **p} for i, p in enumerate(src["passages"])]
    return {"identifier": record_id, "requested": identifier, "title": src["title"], "passages": passages,
            "licence": src["licence"], "origin": src["origin"], "retrieved": dt.date.today().isoformat()}


def save_source(src: dict) -> Path:
    DRAFTS.mkdir(exist_ok=True)
    path = DRAFTS / f"source-{slug(src['requested'])}.json"
    path.write_text(json.dumps(src, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- prompt and model

def source_for_prompt(src: dict) -> str:
    """Numbered passages, most useful sections first, cut at MAX_SOURCE_CHARS."""
    def rank(p):
        sec = p["section"].split(" ")[0]
        return SECTION_PRIORITY.index(sec) if sec in SECTION_PRIORITY else len(SECTION_PRIORITY)
    chosen, total = [], 0
    for p in sorted(src["passages"], key=rank):
        line = f"[{p['id']} | {p['section']}] {p['text']}"
        if total + len(line) > MAX_SOURCE_CHARS:
            continue
        chosen.append((int(p["id"][1:]), line))
        total += len(line)
    return "\n\n".join(line for _, line in sorted(chosen))


def build_prompt(src: dict, max_questions: int) -> tuple[str, str]:
    system = PROMPT_FILE.read_text(encoding="utf-8")
    user = (f"Paper: {src['title'] or '(title not available)'}\nIdentifier: {src['identifier']}\n"
            f"Text available: {src['origin']}\nReturn at most {max_questions} questions.\n\n"
            f"<paper>\n{source_for_prompt(src)}\n</paper>")
    return system, user


def model_config(args) -> dict:
    provider = (args.provider or os.environ.get("FRONTIER_AI_PROVIDER") or "anthropic").lower()
    if provider not in ("anthropic", "openai"):
        raise ExtractError("provider must be 'anthropic' or 'openai' (any OpenAI-compatible API)")
    model = args.model or os.environ.get("FRONTIER_AI_MODEL") or DEFAULT_MODELS.get(provider)
    if not model:
        raise ExtractError("Set the model with --model or FRONTIER_AI_MODEL.")
    key = (os.environ.get("FRONTIER_AI_API_KEY")
           or os.environ.get("ANTHROPIC_API_KEY" if provider == "anthropic" else "OPENAI_API_KEY"))
    if not key:
        raise ExtractError("No API key: set FRONTIER_AI_API_KEY. Without a key, use `fetch` and `build` and let "
                           "your own AI agent do the extraction (see AGENTS.md).")
    base = (args.base_url or os.environ.get("FRONTIER_AI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    return {"provider": provider, "model": model, "key": key, "base_url": base}


def call_model(cfg: dict, system: str, user: str, max_tokens: int = 6000) -> str:
    for attempt in range(3):
        if cfg["provider"] == "anthropic":
            r = requests.post("https://api.anthropic.com/v1/messages", timeout=600, json={
                "model": cfg["model"], "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": user}]},
                headers={"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"})
        else:
            r = requests.post(cfg["base_url"] + "/chat/completions", timeout=600, json={
                "model": cfg["model"], "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                headers={"Authorization": f"Bearer {cfg['key']}"})
        if r.status_code in (429, 500, 502, 503, 529) and attempt < 2:
            time.sleep(20 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise ExtractError(f"AI model request failed: HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        if cfg["provider"] == "anthropic":
            return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        return data["choices"][0]["message"]["content"] or ""
    raise ExtractError("AI model request failed after retries")


def parse_model_output(text: str) -> list:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ExtractError("The AI output contains no JSON object")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ExtractError(f"The AI output is not valid JSON ({exc})") from None
    qs = data.get("questions")
    if not isinstance(qs, list):
        raise ExtractError("The AI output has no 'questions' list")
    return qs


# ---------------------------------------------------------------- checks

def norm_words(text: str) -> list:
    return re.findall(r"[a-z0-9]+", text.lower())


def shingles(words: list, n: int = COPY_RUN) -> set:
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def check_candidate(c: dict, src: dict, source_shingles: set, existing: list) -> str | None:
    """Return None if the candidate is acceptable, else the reason it was rejected."""
    if not isinstance(c, dict):
        return "not an object"
    fields = {"question": (10, 300), "statement": (20, 600), "context_abstract": (150, 1500), "section": (3, 300)}
    for name, (lo, hi) in fields.items():
        v = c.get(name)
        if not isinstance(v, str) or not lo <= len(v.strip()) <= hi:
            return f"'{name}' missing or not {lo}-{hi} characters"
    if not c["question"].strip().endswith("?"):
        return "'question' does not end with a question mark"
    if c.get("tier") not in (0, 1, 2, 3):
        return "'tier' must be 0, 1, 2 or 3"
    if c.get("confidence") not in ("high", "medium"):
        return "confidence is not 'high' or 'medium'"
    anchor = norm_words(str(c.get("anchor_text", "")))
    if len(anchor) < 6:
        return "anchor_text is shorter than 6 words"
    joined = " ".join(anchor)
    if not any(joined in " ".join(norm_words(p["text"])) for p in src["passages"]):
        return "anchor_text not found in the paper (question may not be grounded in the source)"
    for name in ("question", "statement", "context_abstract"):
        if shingles(norm_words(c[name])) & source_shingles:
            return f"'{name}' copies {COPY_RUN} or more consecutive words from the paper"
    t = tokens(c["question"])
    for other_id, other in existing:
        score = jaccard(t, other)
        if score >= DUPLICATE_THRESHOLD:
            return f"duplicate of {other_id} (word overlap {score:.2f})"
    return None


def existing_questions(base: Path = ROOT) -> list:
    out = []
    for p in (base / "records" / "questions").glob("*.json"):
        rec = json.loads(p.read_text(encoding="utf-8"))
        out.append((rec["id"], tokens(rec.get("question", ""))))
    return out


# ---------------------------------------------------------------- records

def make_record(c: dict, ctx: dict, src: dict, rid: str, domain: str, provenance: dict) -> dict:
    context = json.loads(json.dumps(ctx))
    if src["licence"] != "pointer-only":
        context["document"]["licence"] = src["licence"]
    context["section"] = c["section"].strip()
    context["abstract"] = " ".join(c["context_abstract"].split())
    rec = {
        "schema_version": "0.4",
        "id": rid,
        "type": "question",
        "domain": [domain],
        "question": " ".join(c["question"].split()),
        "tier": c["tier"],
        "status": "proposed",
        "context": context,
        "statement": " ".join(c["statement"].split()),
        "provenance": provenance,
        "created": dt.date.today().isoformat(),
        "extensions": {"ai-confidence": c["confidence"], "ai-source-text": src["origin"]},
    }
    if provenance["method"] == "automated":
        rec["notes"] = ("AI-generated, not yet verified by a person. To verify: open the source, check the question "
                        "and texts, and add an entry to 'verifications' (see CONTRIBUTING.md).")
    return rec


def build_records(candidates: list, src: dict, domain: str, provenance: dict, max_questions: int,
                  email: str, base: Path = ROOT, context: dict | None = None) -> tuple[list, list]:
    """Check candidates, write accepted records to records/questions/, validate them.
    Returns (written_paths, rejected[(question_text, reason)])."""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", domain):
        raise ExtractError("domain must be a lower-case short code such as anaes, derm or phys")
    src_shingles = set()
    for p in src["passages"]:
        src_shingles |= shingles(norm_words(p["text"]))
    existing = existing_questions(base)
    if context is None:
        try:
            context = context_from_openalex(src["identifier"], src["retrieved"], mailto=email)
        except Exception as exc:
            raise ExtractError(f"OpenAlex lookup failed for {src['identifier']} ({exc}); context levels 1-3 "
                               "cannot be filled automatically.") from None
    accepted, rejected = [], []
    for c in candidates:
        if len(accepted) >= max_questions:
            rejected.append((str(c.get("question", ""))[:120] if isinstance(c, dict) else "", "over the limit"))
            continue
        reason = check_candidate(c, src, src_shingles, existing)
        if reason:
            rejected.append((str(c.get("question", ""))[:120] if isinstance(c, dict) else "", reason))
            continue
        accepted.append(c)
        existing.append(("this batch", tokens(c["question"])))
    folder = base / "records" / "questions"
    folder.mkdir(parents=True, exist_ok=True)
    written, n = [], 0
    for c in accepted:
        n += 1
        while (folder / f"q-{domain}-{slug(src['identifier'])}-ai{n}.json").exists():
            n += 1
        rid = f"q-{domain}-{slug(src['identifier'])}-ai{n}"
        path = folder / f"{rid}.json"
        path.write_text(json.dumps(make_record(c, context, src, rid, domain, provenance), indent=2,
                                   ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    if written:
        result = subprocess.run([sys.executable, str(base / "tools" / "validate.py"), "--added",
                                 *map(str, written)], capture_output=True, text=True, cwd=base)
        if result.returncode != 0:
            for p in written:
                p.unlink()
            raise ExtractError("Generated records failed validation and were removed:\n" + result.stdout[-2000:])
    return written, rejected


def report(written: list, rejected: list, src: dict, summary_file: str | None, model: str) -> None:
    print(f"Source text: {src['origin']} ({len(src['passages'])} passages)")
    for p in written:
        print(f"  wrote {p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}")
    for q, why in rejected:
        print(f"  rejected: {q!r}: {why}")
    print(f"{len(written)} record(s) written, {len(rejected)} rejected.")
    if summary_file:
        Path(summary_file).write_text(json.dumps({
            "identifier": src["identifier"], "title": src["title"], "source_text": src["origin"], "model": model,
            "written": [p.stem for p in written], "rejected": [{"question": q, "reason": r} for q, r in rejected],
        }, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- commands

def cmd_fetch(args) -> int:
    src = fetch_source(normalise_identifier(args.identifier), args.email,
                       Path(args.text_file) if args.text_file else None)
    path = save_source(src)
    print(f"Saved {len(src['passages'])} passages ({src['origin']}) to {path.relative_to(ROOT)}.")
    print(f"Next: follow {PROMPT_FILE.relative_to(ROOT)}, write the JSON output to a file, then run\n"
          f"  python tools/ai_extract.py build --input <file> --source {path.relative_to(ROOT)} "
          "--domain <code> --contributor <github-name> --tool <your AI tool> --model <model>")
    if args.print_prompt:
        system, user = build_prompt(src, args.max_questions)
        print("\n----- SYSTEM -----\n" + system + "\n----- USER -----\n" + user)
    return 0


def cmd_run(args) -> int:
    cfg = model_config(args)
    max_q = min(args.max_questions, MAX_QUESTIONS_CAP)
    src = fetch_source(normalise_identifier(args.identifier), args.email,
                       Path(args.text_file) if args.text_file else None)
    save_source(src)
    system, user = build_prompt(src, max_q)
    candidates = parse_model_output(call_model(cfg, system, user))
    provenance = {"method": "automated", "contributor": args.contributor,
                  "tool": f"{TOOL_NAME}{' (' + args.route + ')' if args.route else ''}", "model": cfg["model"]}
    written, rejected = build_records(candidates, src, args.domain, provenance, max_q, args.email)
    report(written, rejected, src, args.summary_file, cfg["model"])
    return 0


def cmd_build(args) -> int:
    src = json.loads(Path(args.source).read_text(encoding="utf-8"))
    candidates = parse_model_output(Path(args.input).read_text(encoding="utf-8"))
    method = "ai-assisted" if args.checked else "automated"
    provenance = {"method": method, "contributor": args.contributor, "tool": args.tool, "model": args.model}
    written, rejected = build_records(candidates, src, args.domain, provenance,
                                      min(args.max_questions, MAX_QUESTIONS_CAP), args.email)
    report(written, rejected, src, args.summary_file, args.model)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, need_identity=True):
        p.add_argument("--email", default="frontier-registry@users.noreply.github.com",
                       help="contact address sent to NCBI and OpenAlex, as their guidelines ask")
        p.add_argument("--max-questions", type=int, default=5, help=f"at most this many (cap {MAX_QUESTIONS_CAP})")
        if need_identity:
            p.add_argument("--domain", required=True, help="domain short code, e.g. anaes, derm, phys")
            p.add_argument("--contributor", required=True, help="GitHub username of the person submitting")
            p.add_argument("--summary-file", help="also write a JSON summary here")

    f = sub.add_parser("fetch", help="download the paper text into drafts/")
    f.add_argument("identifier")
    f.add_argument("--text-file", help="use this plain-text file as the paper text")
    f.add_argument("--print-prompt", action="store_true", help="also print the full prompt")
    common(f, need_identity=False)
    f.set_defaults(func=cmd_fetch)

    r = sub.add_parser("run", help="fetch, ask the AI model, build records")
    r.add_argument("identifier")
    r.add_argument("--text-file", help="use this plain-text file as the paper text")
    r.add_argument("--provider", help="anthropic or openai")
    r.add_argument("--model", help="model name")
    r.add_argument("--base-url", help="base URL for an OpenAI-compatible API")
    r.add_argument("--route", help=argparse.SUPPRESS)
    common(r)
    r.set_defaults(func=cmd_run)

    b = sub.add_parser("build", help="build records from AI output written by any AI")
    b.add_argument("--input", required=True, help="file with the AI's JSON output (format: tools/ai_prompt.md)")
    b.add_argument("--source", required=True, help="the drafts/source-*.json file written by fetch")
    b.add_argument("--tool", required=True, help="the AI tool used, e.g. 'Claude Code', 'Codex CLI', 'ChatGPT'")
    b.add_argument("--model", required=True, help="model name and version")
    b.add_argument("--checked", action="store_true",
                   help="I checked every question against the paper myself (records become 'ai-assisted')")
    common(b)
    b.set_defaults(func=cmd_build)

    args = ap.parse_args()
    try:
        return args.func(args)
    except ExtractError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if getattr(args, "summary_file", None):
            Path(args.summary_file).write_text(json.dumps({"error": str(exc)}), encoding="utf-8")
        return 1


if __name__ == "__main__":
    sys.exit(main())
