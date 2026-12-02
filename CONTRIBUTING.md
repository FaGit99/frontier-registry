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
