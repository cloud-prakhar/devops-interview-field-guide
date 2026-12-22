# Contributing

Thank you for helping. This guide is only useful if every answer is correct, original and well explained, so the bar is deliberately high. Maintainers and AI assistants follow the same rules, which are summarised in [CLAUDE.md](CLAUDE.md).

[Home](README.md) · [Article template](templates/question-template.md) · [Coverage report](indexes/coverage-report.md)

## What makes a good question

- **One clear spoken question** an interviewer could ask in one or two breaths. Give just enough context to reason, and don't give away the diagnosis.
- **A distinct skill.** Before writing, search the catalogue by symptom, mechanism, expected action and trade-off, not only by title. If the skill is already tested, improve that article or add a follow-up instead.
- **Calibrated to its band.** Foundations explains and performs safe tasks. Practitioner debugs and recovers independently. Senior designs for failure and quantifies trade-offs. Lead owns cross-team decisions, risk, budget and communication.
- **Original.** No interview dumps, no claims that a company asks this question, and no scoring rubric attributed to an employer.

## Writing rules

1. Copy [the template](templates/question-template.md). Keep the section headings exactly. The validator checks them.
2. Use plain conversational English. Expand an abbreviation the first time it appears in each article.
3. The answer under *How I’d answer in the interview* is first person and spoken. Never invent employment history (“at my last company…”).
4. *How it works and why* must teach the mechanism in order: assumptions, the flow of data or control, alternatives, and the consequence of a wrong choice.
5. Incidents: list first checks in priority order, the evidence that confirms or rules out each cause, mitigation, rollback triggers, recovery signals and prevention. Keep observations separate from hypotheses.
6. Designs: state workload, dependencies, permissions, request path, failure paths, recovery objectives, observability, cost drivers and an alternative. Senior answers quantify at least one trade-off. Lead answers include ownership, phased rollout, exit criteria and communication.
7. Code: runnable, with error handling, expected behaviour and tests where practical. Default to local or read-only commands. Never include real secrets, account IDs or broad permissions. Label illustrative output.
8. Prices: say whether rates are hypothetical or published. If published, give service, region, currency, unit, date and source, and show the arithmetic.
9. Diagrams: use GitHub-compatible ```` ```mermaid ```` blocks with labelled arrows and colours (`classDef` for flowcharts, `box` or `rect` for sequence diagrams). Explain how to read each one. No ASCII art. Every architecture question needs at least one diagram.

## Sources and verification

- Open each source before you cite it. Prefer official documentation: cloud providers, Git and GitHub, Linux man-pages and kernel docs, Jenkins, HashiCorp, Python, Kubernetes, Ansible, provider architecture centres, and the Google SRE books.
- Link the exact page that supports the claim. Paraphrase; don't copy.
- Each article needs at least one `- Official:` reference and one distinct `- Study:` resource, each followed by `— Reading goal: …`.
- Set `**Verified:**` to the date you actually checked the sources. Never guess a date.
- Unverified work stays in the local, git-ignored `.interview-drafts/` folder and does not count toward published totals.

## IDs and files

- File name: `<ID>-<short-slug>.md` in the band folder, for example `questions/03-senior/S-014-untrusted-input-in-workflows.md`.
- IDs are stable. Use the next unused number in the band. Never renumber or reuse an ID, even after deleting an article.
- Metadata values must come from the fixed lists in `tools/fieldguide.py` (technologies, styles, roles, domains).

## Checks before a pull request

```bash
python3 tools/fieldguide.py build                       # regenerate indexes; commit the result
python3 tools/fieldguide.py check                       # must report 0 errors
python3 -m unittest tools/test_fieldguide.py            # validator self-tests
python3 tools/fieldguide.py links --out .reports/links.txt   # optional: fetch every external URL (network)
python3 tools/fieldguide.py mermaid --out .reports/mermaid   # optional: extract diagrams, then:
npm --prefix tools/mermaid install && npm --prefix tools/mermaid run check
```

The validator checks structure, metadata, links, diagrams and coverage. It **cannot** tell whether a claim is true. Reviewers still read every changed article against its sources.

## Licence of contributions

By opening a pull request you agree that your contribution is licensed under the same terms as the rest of the repository: [CC BY 4.0](LICENSES/CC-BY-4.0.txt) for written content and the [MIT License](LICENSES/MIT.txt) for code. See [LICENSE](LICENSE).

## Branch rules

`main` is protected by a repository ruleset (stored in [.github/rulesets/main.json](.github/rulesets/main.json)). Changes land through a pull request with one approval, stale approvals are dismissed after new pushes, review conversations must be resolved, and force pushes and branch deletion are blocked. Only repository admins can bypass these rules.
