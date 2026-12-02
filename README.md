# Frontier Registry

An open register of **unanswered research questions**, the **answers** proposed for them, and the **evidence** behind those answers. Anyone can contribute: by hand, with a crawler, or by asking an AI to read a paper and propose its open questions. Every record has a fixed format, names its source, and says whether a person or a machine produced it.

Pilot domains:
- **Anaesthesia and perioperative care**: 34 seed questions from three published research-priority lists and recent ML literature.
- **Dermatology**: 6 questions raised by a 2025 systematic review of AI for skin-disease diagnosis in low- and middle-income countries (PMID 41023774), with partial answers and evidence for 3 of them (`q-derm-lmic-*`).
- **Physics**: 5 questions on nucleon short-range correlations in neutron-star matter, raised by a 2025 review (arXiv:2512.23455), with a partial answer for 1 of them (`q-phys-nssrc-*`). The tiers were defined for clinical work; for physics read Tier 1 as computation with public models or data and Tier 3 as needing new experiments or observations.

## How it works

```
records/questions/   one JSON file per open question     (id starts with q-, with five-level context)
records/answers/     one JSON file per proposed answer   (id starts with a-, points to a question)
records/evidence/    one JSON file per piece of evidence (id starts with e-, points to an answer or question)
schema/              record.schema.json: the format every record must follow
tools/               validate.py, ai_extract.py (+ ai_prompt.md, ai_issue_submit.py), frontier_crawler.py,
                     build_register.py, openalex.py
AGENTS.md            instructions that AI agents follow in this repository
tests/               pytest suite (runs on every pull request)
```

1. **Contribute** records as files in a pull request (see [CONTRIBUTING.md](CONTRIBUTING.md)), or let an AI do it: point your own AI agent at this repository and a paper ([AGENTS.md](AGENTS.md)), or use the *Submit a paper* issue form.
2. **Automatic checks** run on every pull request: format, required fields, licence field, working references between records, duplicates.
3. **Human review**: a maintainer checks content against the source and merges.
4. **Status** of a question is changed only by maintainers, after review. New questions always start as `proposed`.

Issues are for people: claiming a question, disputing a record, submitting a paper through the form. Records themselves are always files in a pull request.

## AI-generated questions

`tools/ai_extract.py` lets any AI read a paper and propose the open questions the paper itself raises. Before a candidate becomes a record, the tool checks that it is anchored in the paper's text, written in its own words (no 8 consecutive words shared with the paper), in the right format, and not a duplicate. The records carry `provenance.method: "automated"` and stay **unverified** until a person checks them against the source and adds a `verifications` entry. `register.csv` has a `verified` column, so users can filter them out. An unverified question cannot be advanced beyond `proposed`.

Example: the three `q-anaes-pmid41536646-ai*` questions were produced this way (route A, see CONTRIBUTING.md) from an open-access cohort-study protocol, and are still unverified.

## Five levels of context for every question

Each question record carries its context from broad to narrow, so a reader (or an AI) can place it without opening the paper:

| Level | Field in the record | Example (q-anaes-ml-02) | Filled by |
|---|---|---|---|
| 1. Scientific area | `context.area` (domain > field > subfield) | Health Sciences > Medicine > Anesthesiology and Pain Medicine | OpenAlex, checked by contributor |
| 2. Related areas of the paper | `context.related_areas` | Anesthesia and Pain Management; AI in Healthcare and Education | OpenAlex topics |
| 3. The paper that raised the question | `context.document` | 2024 systematic review, PMID 39322472 | OpenAlex metadata |
| 4. Section in the paper | `context.section` | Results, postoperative complications; Discussion | Contributor |
| 5. The question | `question` | Does HPI-guided management reduce postoperative AKI or complications? | Contributor |

Plus `context.abstract`: 150 to 1,500 characters, in the contributor's own words, on what is known, what the paper says is missing, and why it matters.

Levels 1 to 3 use the [OpenAlex](https://openalex.org) classification (4 domains, 26 fields, 252 subfields, about 4,500 topics). OpenAlex assigns topics with a model, so they can be wrong: if you correct the area, set `assigned_by` to `contributor`. Get the levels for any paper with `python tools/openalex.py PMID:39322472`.

**Pilot status:** the 32 questions from the priority-setting lists have context abstracts that describe only where the question came from. Writing their subject-matter context is an open Tier 0 task (see `notes` in each record).

## Tiers: what a question needs

| Tier | Task | Who | Verification |
|---|---|---|---|
| 0 | Is it still open? (literature check) | Anyone + AI | Second person confirms sources |
| 1 | Analysis of public data | Basic science background + AI | Reproducible code, reviewer re-runs it |
| 2 | Restricted data | Credentialed researchers | Peer review |
| 3 | Patients, trials, lab | Clinical teams | Standard clinical research |

## Statuses

`proposed` → `confirmed-open` → `claimed` → `evidence-submitted` → `reviewed` → `closed` / `partially-closed` / `already-answered` / `reopened`

Every status change is recorded in the record's `reviews` list by a maintainer listed in `MAINTAINERS`; the automatic check rejects a status that the review history does not explain. Records may also carry free-form `extensions` for metadata the schema does not cover. Details in [CONTRIBUTING.md](CONTRIBUTING.md).

## Rules

- A question closes only with linked evidence and at least one independent human reviewer. AI never closes a question on its own, and an AI-generated question must be verified by a person before its status can change.
- `statement` fields are always in the contributor's own words. Copied text from sources is not accepted.
- Only crawl sources whose terms allow it (see CONTRIBUTING.md).

## Quick start

```bash
pip install -r requirements.txt
python tools/validate.py          # check all records
python tools/build_register.py    # write register.csv (one row per question) and register_links.csv (one row per link)
pip install -r requirements-dev.txt && python -m pytest tests   # unit tests
```

## Status of this repository

Pilot, schema version 0.4. The format will change as we learn; changes go through pull requests.

## Licence: free for any purpose, by anyone

| What | Licence | File |
|---|---|---|
| The records (everything in `records/`) | [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/): public-domain dedication | [LICENSE-DATA](LICENSE-DATA) |
| Everything else (code, schema, documentation) | [MIT No Attribution (MIT-0)](https://opensource.org/license/MIT-0) | [LICENSE](LICENSE) |

Neither requires attribution. Citing the registry is welcome but not required.

**What CC0 covers:** the records themselves: questions, own-words statements, identifiers and metadata. It does not cover the papers and datasets that records point to; those keep their own licences, which is why every record names its source's licence.
