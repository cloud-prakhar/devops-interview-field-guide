# CLAUDE.md — project handbook

Public, concise rules for anyone (human or AI assistant) editing this repository. Private working notes live in the git-ignored `memory.md`. Never copy private prompts, secrets or personal details into tracked files.

[Home](README.md) · [Contributing](CONTRIBUTING.md)

## What this repository is

An original study guide of interview questions for DevOps, SRE and Cloud Platform roles. Each question is one Markdown article with a spoken question, a model answer, a full explanation, a worked example, an answered follow-up, a practice task and verified references.

## Layout

| Path | Purpose |
| --- | --- |
| `questions/01-foundations/` … `04-lead/` | Articles `F-###`, `P-###`, `S-###`, `L-###`. Band `README.md` files are generated. |
| `indexes/` | Generated: by technology, by domain, role map, coverage report |
| `mock-interviews/` | Hand-written timed rounds that reuse existing IDs (never counted as questions) |
| `templates/question-template.md` | Article template |
| `tools/fieldguide.py` | Validator and index generator (stdlib only) |
| `tools/test_fieldguide.py` | Validator self-tests with temporary fixtures |
| `tools/mermaid/` | Optional Mermaid syntax check (Node, `mermaid` + `jsdom`) |
| `.interview-drafts/` | Git-ignored: coverage plan and unverified drafts |

## Article schema (single source of truth)

- File: `questions/<band-folder>/<ID>-<slug>.md`. H1: `# <ID> · <Title>`. Then a blockquote with the spoken question.
- Metadata line, keys in this order: `**ID:** · **Band:** · **Technology:** · **Style:** · **Roles:** · **Domains:** · [**Also:**] · **Verified:**`
  - Band: Foundations | Practitioner | Senior | Lead
  - Technology (one primary): AWS, Git and GitHub, GitHub Actions, Linux, Jenkins, Terraform, Python, Kubernetes, Ansible, Azure, Google Cloud
  - Style: Concept | Hands-on | Incident | Architecture | Decision
  - Roles: DevOps, SRE, Cloud Platform
  - Domains: Architecture, Reliability, Networking, Databases, Analytics, Security, Performance, Cost, Well-Architected
- Then the back link `[← … index](README.md)` and six `##` sections in order: What I’m listening for · How I’d answer in the interview · How it works and why · Worked example · What changes if… · Practice and references.
- Spoken answer, follow-up answer and answer key go inside `<details>` blocks.
- References: lines starting `- Official:` (allow-listed official domain) and `- Study:`, each with `— Reading goal:`.
- A per-band worked cost exercise uses the heading `### Worked cost exercise` in a Cost-tagged article.

## Editorial rules (stable)

- Original material only. Never claim a question comes from a named company, and never attribute a rubric to an employer.
- Plain conversational English. Expand abbreviations on first use in each article. No invented employment history.
- Verify every factual claim against an opened official source. Record the real verification date. Never fabricate URLs, test results or dates.
- Label illustrative output and hypothetical prices. Use placeholders such as `123456789012`, `<your-org>`, `i-0abc123example`.
- Mermaid diagrams: coloured, labelled arrows, explained in prose, consistent with the answer. No ASCII diagrams.
- Stable IDs: never renumber or reuse. Link related questions only when the target exists.
- Prefer local or read-only commands. Optional cloud labs must state charges and teardown.

## Commands

```bash
python3 tools/fieldguide.py build                    # regenerate indexes (run after any article change)
python3 tools/fieldguide.py check                    # progress mode; must be 0 errors
python3 tools/fieldguide.py check --mode release     # strict release gate (coverage minimums)
python3 tools/fieldguide.py stats                    # counts by band, technology and style
python3 -m unittest tools/test_fieldguide.py         # validator self-tests
python3 tools/fieldguide.py links --out .reports/links.txt      # network: fetch every external URL
python3 tools/fieldguide.py mermaid --out .reports/mermaid && npm --prefix tools/mermaid install && npm --prefix tools/mermaid run check
git check-ignore -v -- MASTER_PROMPT.md UPDATE_PROMPT.md memory.md   # must match all three
git ls-files -- MASTER_PROMPT.md UPDATE_PROMPT.md memory.md          # must print nothing
```

## Workflow per batch (5–10 articles)

1. Check the plan in `.interview-drafts/coverage-plan.md` and the coverage report for the least-covered combination.
2. Open the sources and verify the claims, then write the articles.
3. `build`, `check`, unit tests, link check and Mermaid parse. Fix everything before moving on.
4. Review the diff. Update this handoff and `memory.md`.

## Current handoff

- Published: 200 articles (F-001–F-050, P-001–P-050, S-001–S-050, L-001–L-050). Every band meets every technology minimum and matches its style targets exactly. Google Cloud (batch 15) is complete, including Google Cloud Well-Architected reviews F-050, P-050, S-050 and L-050, and the BigQuery cost exercise in P-049. `check --mode release` passes with 0 errors and 0 warnings. Two mock rounds per band exist (round 2 covers Kubernetes, Terraform, Ansible, Azure and Google Cloud); band READMEs link every round.
- Initial acceptance criteria are met. Next: owner review and commit. Future additions must keep IDs stable, must not create cloud resources, and must keep the release gate green.
- Licence chosen by the owner: CC BY 4.0 for content, MIT for `tools/` and code blocks (`LICENSE`, `LICENSES/`). `main` is protected by the ruleset in `.github/rulesets/main.json`; only repository admins can bypass it.
