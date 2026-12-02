#!/usr/bin/env python3
"""Fill context levels 1-3 of a question from OpenAlex (https://openalex.org, data CC0).

  level 1  area           domain > field > subfield of the paper's primary topic
  level 2  related_areas  all topics OpenAlex assigns to the paper
  level 3  document       identifier, title, year, licence, OpenAlex id

Levels 4 (section), the context abstract and level 5 (the question) are written by the contributor.
OpenAlex topic assignment is a model prediction: check it, and correct it if it is wrong
(then set area.assigned_by to "contributor").

CLI:  python tools/openalex.py PMID:39322472        -> prints the context block as JSON
"""
import datetime as dt
import json
import sys
import time

import requests

API = "https://api.openalex.org/works/"
DEFAULT_MAILTO = "frontier-registry@users.noreply.github.com"
MIN_INTERVAL = 0.2  # seconds between calls from this process (shared by all callers)
_last_call = 0.0
SELECT = "id,title,publication_year,primary_topic,topics,primary_location"
LICENCE_MAP = {
    "cc0": "CC0", "public-domain": "public-domain", "cc-by": "CC-BY", "cc-by-sa": "CC-BY-SA",
    "cc-by-nc": "CC-BY-NC", "cc-by-nc-sa": "CC-BY-NC-SA", "cc-by-nc-nd": "CC-BY-NC-ND", "cc-by-nd": "CC-BY-ND",
}


def openalex_key(identifier: str) -> str:
    kind, _, value = identifier.partition(":")
    if kind == "PMID":
        return f"pmid:{value}"
    if kind == "PMCID":
        return f"pmcid:{value}"
    if kind == "DOI":
        return f"doi:{value}"
    if kind == "arXiv":
        return f"doi:10.48550/arXiv.{value.split('v')[0]}"
    raise ValueError(f"OpenAlex lookup not supported for {identifier}")


def _wait() -> None:
    """One limiter for every OpenAlex call in this process."""
    global _last_call
    delay = _last_call + MIN_INTERVAL - time.monotonic()
    if delay > 0:
        time.sleep(delay)
    _last_call = time.monotonic()


def fetch(identifier: str, mailto: str = DEFAULT_MAILTO) -> dict:
    """mailto identifies the caller to OpenAlex; pass the contributor's address where known."""
    _wait()
    r = requests.get(API + openalex_key(identifier), params={"select": SELECT, "mailto": mailto}, timeout=60)
    r.raise_for_status()
    return r.json()


def context_from_openalex(identifier: str, retrieved: str | None = None, mailto: str = DEFAULT_MAILTO) -> dict:
    """Return the area, related_areas and document parts of a question's context."""
    w = fetch(identifier, mailto=mailto)
    pt = w.get("primary_topic")
    if not pt:
        raise ValueError(f"OpenAlex has no topic for {identifier}; fill area by hand")
    lic = (w.get("primary_location") or {}).get("license")
    return {
        "area": {
            "domain": pt["domain"]["display_name"],
            "field": pt["field"]["display_name"],
            "subfield": pt["subfield"]["display_name"],
            "assigned_by": "openalex",
        },
        "related_areas": [t["display_name"] for t in w.get("topics", [])] or [pt["display_name"]],
        "document": {
            "identifier": identifier,
            "title": w["title"],
            "year": w["publication_year"],
            "licence": LICENCE_MAP.get(lic, "pointer-only"),
            "openalex_id": w["id"].rsplit("/", 1)[-1],
            "retrieved": retrieved or dt.date.today().isoformat(),
        },
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(json.dumps(context_from_openalex(sys.argv[1]), indent=2, ensure_ascii=False))
