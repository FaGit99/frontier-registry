# Contributing

Thank you for helping map what we do not yet know. 
**Licence of contributions.** By opening a pull request you agree that records you submit are dedicated to the public domain under [CC0 1.0](LICENSE-DATA) and that code you submit is licensed under [MIT-0](LICENSE). Submit only what you have the right to release this way: your own words and your own code.

There are four ways to contribute. The quickest is **4. Let an AI do it**.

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

## 4. Let an AI do it

You can ask an AI to read a paper, find the questions the paper itself says are open, and submit them. Every question is checked automatically before it becomes a record:

- **grounded:** the AI must quote a short passage from the paper, and the tool confirms it is really there (this catches invented questions). The quote is then discarded, never stored;
- **own words:** no field may share 8 or more consecutive words with the paper;
- **format and duplicates:** as for every other record.

The records get `provenance.method: "automated"`, status `proposed`, and count as **unverified** until a person checks them (see "Verify a record" below). Unverified records can be merged; the register shows them with `verified = no`.

**Route A: with your own AI agent** (Claude Code, Codex, Copilot, Cursor, Gemini CLI, …). Open this repository in the agent and say, for example:

> Review PMID:41536646, extract its open questions for domain anaes and submit them. My GitHub username is YOUR_NAME.

The agent follows [AGENTS.md](AGENTS.md): it fetches the paper with `tools/ai_extract.py fetch`, extracts the questions following [tools/ai_prompt.md](tools/ai_prompt.md), builds and checks the records with `tools/ai_extract.py build`, and opens a pull request. No API key is needed beyond your agent. With an API key you can also run everything in one command:

```bash
export FRONTIER_AI_API_KEY=...   # Anthropic by default; FRONTIER_AI_PROVIDER=openai for any OpenAI-compatible API
python tools/ai_extract.py run PMID:41536646 --domain anaes --contributor YOUR_NAME --email you@example.org
```

**Route B: the "Submit a paper" form** (no Git needed, only a GitHub account). Open a new issue, choose *Submit a paper*, and enter the identifier and domain. A GitHub Action runs the extraction, opens the pull request for you, and posts the link on your issue. This route uses the repository's AI key; until the owner has configured one, the form replies that it is not switched on yet. Limits: 3 submissions per person and 20 in total per 24 hours (configurable).

**Which text the AI reads.** The open-access full text from the PMC Open Access Subset (through the BioC API) when available, otherwise the abstract (PubMed, arXiv or OpenAlex). Papers outside the open-access subset therefore yield fewer questions. If you have the right to use a paper's full text, convert it to plain text and pass `--text-file` (route A).

## Verify a record

Anyone can verify an AI-generated record. Open the source, check the question, statement, context abstract, section and tier against it, fix anything that is wrong, and add an entry to `verifications` in the same pull request:

```json
"verifications": [
  { "date": "2026-12-03", "by": "YOUR_NAME", "result": "confirmed" }
]
```

| `result` | Meaning |
|---|---|
| `confirmed` | Matches the source as written |
| `corrected` | Matches the source after your edits in this pull request |
| `rejected` | Not a genuine open question, or not in the source; give the reason in `note`. Maintainers then remove or fix the record |

Contributors add verifications; they do not edit `reviews` or `status`. An automated question cannot leave status `proposed` until its latest verification is `confirmed` or `corrected`; the automatic check enforces this.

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

**Switching on route B (owner):**

1. Add the repository secret `FRONTIER_AI_API_KEY` (Settings → Secrets and variables → Actions). Usage is billed to that key.
2. Optionally set repository variables `FRONTIER_AI_PROVIDER` (`anthropic` or `openai`), `FRONTIER_AI_MODEL`, `FRONTIER_AI_BASE_URL`, `FRONTIER_AI_USER_DAILY`, `FRONTIER_AI_TOTAL_DAILY`.
3. Tick Settings → Actions → General → "Allow GitHub Actions to create and approve pull requests".
4. Pull requests opened by the workflow run their checks only after someone with write access clicks "Approve workflows to run" on the pull request (a GitHub safety rule for bot-created pull requests).

