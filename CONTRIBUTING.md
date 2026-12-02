# Contributing

Thank you for helping map what we do not yet know. 
**Licence of contributions.** By opening a pull request you agree that records you submit are dedicated to the public domain under [CC0 1.0](LICENSE-DATA) and that code you submit is licensed under [MIT-0](LICENSE). Submit only what you have the right to release this way: your own words and your own code.

There are three ways to contribute.

## 1. Check whether a question is still open (Tier 0, easiest)

1. Pick a question with status `proposed` from `register.csv` or `records/questions/`.
2. Open a **Claim** issue so nobody duplicates your work.
3. Or write the missing subject-matter context abstract for a seed question (see its `notes`).
4. Search the literature. Then submit, as a pull request:
   - nothing found → an **answer** record with `"verdict": "no-answer-found"` and the searches you ran in `notes`;
   - an answer found → an **answer** record plus one **evidence** record per source.

## 2. Add records by hand

Copy an existing record from `records/` as a template (`records/questions/q-anaes-ml-02.json` is the complete example), get levels 1 to 3 of the context with `python tools/openalex.py <identifier>`, change every field, save it as `<id>.json` in the right folder, run `python tools/validate.py`, open a pull request.

**ID format:** `q-<domain>-<something-unique>`, e.g. `q-anaes-pmid12345678-3`. Answers `a-…`, evidence `e-…`.

## 3. Crawl the literature with the reference crawler

```bash
python tools/frontier_crawler.py crawl --query "anesthesia[MeSH Terms] AND delirium" \
    --domain anaes --max 50 --contributor YOUR_GITHUB_NAME --email you@example.org
```

The crawler scans PubMed abstracts for sentences that signal an open question and writes **drafts** to `drafts/` (not tracked by git). Drafts cannot be submitted until a person has:

1. opened the source and confirmed it is a genuine open question (delete the draft otherwise);
2. written `question`, `statement` and `context.abstract` in their own words;
3. checked `tier`, and checked `context.area` (the crawler fills levels 1 to 3 from OpenAlex; correct the area if it is wrong and set `assigned_by` to `contributor`);
4. run `python tools/frontier_crawler.py promote drafts/<id>.json --method human` (or `--method ai-assisted --model "<model and version>"` if AI wrote the text).

The crawler is a candidate finder, nothing more. It uses fixed phrase patterns and misses many gaps; expect a few hits per 50 abstracts.

### Rules for crawlers (yours or ours)

- **PubMed E-utilities:** no more than 3 requests per second without an NCBI API key, 10 per second with one. Send `tool` and `email`. The reference crawler enforces this.
- **PubMed Central full text:** only the PMC Open Access Subset, only through PMC's designated services (Cloud Service, OA Web Service API, OAI-PMH, E-utilities, BioC API). Other automated bulk downloading from PMC is prohibited. Licences vary per article; record the article's licence in `source.licence`.
- **Anything else:** follow the site's terms and robots.txt. If reuse is not clearly permitted, use `"licence": "pointer-only"` and store only the identifier and your own summary.
- **Never** copy abstracts or full text into records.
- **Do not create issues or comments automatically.** Bulk automated activity on GitHub breaks GitHub's Acceptable Use Policies. Submit records as files in a pull request.

## Provenance is mandatory

Every record states `provenance.method`:

| Method | Meaning |
|---|---|
| `human` | A person read the source and wrote the record |
| `ai-assisted` | A person used AI and checked the result against the source |
| `automated` | Produced by a tool without line-by-line human checking |

For `ai-assisted` and `automated`, `tool` is required and `model` is expected. This lets us find and withdraw everything produced by a faulty tool or model version.

## Review

Maintainers check that each record matches its source, that statements are not copied, and that the question is not a duplicate. Only maintainers change `status`.

## Links between records

`supports` on an evidence record is the single source of truth. An answer's `evidence_ids` must list exactly the evidence records whose `supports` points to that answer; the automatic check rejects any mismatch in either direction. Evidence that bears on a question without backing a specific answer points `supports` at the question.

## Duplicates

The automatic check warns when two questions share most of their words (word overlap of 0.85 or more). It does not detect the same question phrased in different words. Before submitting, search `records/questions/` for the key terms of your question. If an existing question asks the same thing:

- same question, same scope: do not add a new one; add your source as evidence or note it in a dispute or claim issue;
- narrower or broader scope (another population, setting or disease): add it as a new question and name the related question ID in `notes`.

Maintainers merge duplicates that slip through by keeping the older ID and recording the merged ID in its `notes`.

## When to set `assigned_by: "contributor"`

Levels 1 to 3 of a question's context come from OpenAlex, which assigns topics with a model. Keep `assigned_by: "openalex"` only if you checked the area and left it unchanged. If you change `domain`, `field` or `subfield`, set `assigned_by: "contributor"` and give the reason in `notes` (for example the paper's arXiv primary category, or what the paper actually covers). Use OpenAlex's own subfield names, which you can look up at `https://api.openalex.org/subfields?search=<word>`.

## Extensions: metadata the schema does not cover

Any record may carry an `extensions` object for metadata the core schema has no field for:

```json
"extensions": { "study-design": "cohort", "sample-size": 412 }
```

Keys must be lower-case kebab-case; values are not checked. Use extensions sparingly and check first whether another record already uses a key for the same thing, so keys stay consistent. A key that proves useful across many records becomes a core field in a later schema version.

## Reviews and status changes (maintainers)

Reviews are recorded in the record itself, in `reviews`, oldest first. Only people listed in `MAINTAINERS` may appear as reviewers; contributors do not edit `reviews` or `status`.

```json
"status": "partially-closed",
"reviews": [
  { "date": "2026-12-03", "reviewer": "FaGit99", "action": "approved",
    "pull_request": "https://github.com/FaGit99/frontier-registry/pull/12" },
  { "date": "2026-12-03", "reviewer": "FaGit99", "action": "status-change",
    "from_status": "proposed", "to_status": "partially-closed", "note": "Answer covers abdominal surgery only." }
]
```

| `action` | Meaning |
|---|---|
| `approved` | Content checked against the source and accepted |
| `changes-requested` | Content needs correction before acceptance |
| `status-change` | Status changed; needs `from_status` and `to_status` |
| `comment` | Note without a decision |

The automatic check enforces:

- a question's `status` equals the `to_status` of its last status change, or `proposed` if there is none;
- status changes form a chain that starts at `proposed`;
- `closed`, `partially-closed` and `already-answered` need an approval or status change by a maintainer other than the record's contributor, and at least one answer with linked evidence;
- review dates are in order and not before `created`.

The pull request and git history remain the full record of the discussion; `reviews` is the summary that travels with the record.

**Repository settings (owner):** the check cannot see who opened a pull request, so a pull request could add its author to `MAINTAINERS`. Switch on branch protection for `main` with "Require a pull request before merging", "Require review from Code Owners" (see `.github/CODEOWNERS`) and the "Validate records" status check.

