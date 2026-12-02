# Frontier Registry

An open register of **unanswered research questions**, the **answers** proposed for them, and the **evidence** behind those answers. Anyone can contribute, by hand or with a crawler. Every record has a fixed format, names its source, and says whether a person or a machine produced it.

Pilot domain: **anaesthesia and perioperative care** (34 seed questions from three published research-priority lists and recent ML literature).

## How it works

```
records/questions/   one JSON file per open question     (id starts with q-)
records/answers/     one JSON file per proposed answer   (id starts with a-, points to a question)
records/evidence/    one JSON file per piece of evidence (id starts with e-, points to an answer or question)
schema/              record.schema.json: the format every record must follow
tools/               validate.py, frontier_crawler.py, build_register.py
```

1. **Contribute** records as files in a pull request (see [CONTRIBUTING.md](CONTRIBUTING.md)).
2. **Automatic checks** run on every pull request: format, required fields, licence field, working references between records, duplicates.
3. **Human review**: a maintainer checks content against the source and merges.
4. **Status** of a question is changed only by maintainers, after review. New questions always start as `proposed`.

Issues are for people: claiming a question, disputing a record. Records themselves are never submitted as issues.

## Tiers: what a question needs

| Tier | Task | Who | Verification |
|---|---|---|---|
| 0 | Is it still open? (literature check) | Anyone + AI | Second person confirms sources |
| 1 | Analysis of public data | Basic science background + AI | Reproducible code, reviewer re-runs it |
| 2 | Restricted data | Credentialed researchers | Peer review |
| 3 | Patients, trials, lab | Clinical teams | Standard clinical research |

## Statuses

`proposed` → `confirmed-open` → `claimed` → `evidence-submitted` → `reviewed` → `closed` / `partially-closed` / `already-answered` / `reopened`

## Rules

- A question closes only with linked evidence and at least one independent human reviewer. AI never closes a question on its own.
- `statement` fields are always in the contributor's own words. Copied text from sources is not accepted.
- Only crawl sources whose terms allow it (see CONTRIBUTING.md).

## Quick start

```bash
pip install -r requirements.txt
python tools/validate.py          # check all records
python tools/build_register.py    # write register.csv (one row per question)
```

## Status of this repository

Pilot, schema version 0.1. The format will change as we learn; changes go through pull requests.

## Licence: free for any purpose, by anyone

| What | Licence | File |
|---|---|---|
| The records (everything in `records/`) | [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/): public-domain dedication | [LICENSE-DATA](LICENSE-DATA) |
| Everything else (code, schema, documentation) | [MIT No Attribution (MIT-0)](https://opensource.org/license/MIT-0) | [LICENSE](LICENSE) |

Neither requires attribution. Citing the registry is welcome but not required.

**What CC0 covers:** the records themselves: questions, own-words statements, identifiers and metadata. It does not cover the papers and datasets that records point to; those keep their own licences, which is why every record names its source's licence.
