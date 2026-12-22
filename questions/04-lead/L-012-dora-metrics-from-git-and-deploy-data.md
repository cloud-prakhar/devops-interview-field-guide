# L-012 · DORA metrics from Git and deployment data, without gaming them

> “The CTO wants DORA metrics for our 40 teams by next quarter, ‘so we can see who's performing’. Explain what the metrics are, how you'd compute them from data we already have in Git, GitHub and our incident tool, and what you'd push back on.”

**ID:** L-012 · **Band:** Lead · **Technology:** Git and GitHub · **Style:** Concept · **Roles:** DevOps, SRE · **Domains:** Analytics, Reliability · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You can name the **current DORA metrics** and what each measures.
  - **Throughput:** change lead time, deployment frequency and failed deployment recovery time.
  - **Instability:** change fail rate and deployment rework rate.
- You can define each one **precisely enough to compute**: what counts as a deployment, a change, a failure, a recovery.
- You know where the data lives and its traps:
  - commit timestamps change on rebase;
  - deploys need a reliable event;
  - failures need a link from incidents to deployments.
- You push back on using them to **rank teams**: DORA warns against setting metrics as goals, comparing very different applications, and competing.
- You present them as a **trend per service** that teams own, alongside other measures.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“DORA currently describes five software delivery metrics in two groups.

Throughput:
- **Change lead time:** from a change being committed to version control to it running in production.
- **Deployment frequency:** how often we deploy.
- **Failed deployment recovery time:** how long it takes to recover from a deployment that fails and needs immediate intervention.

Instability:
- **Change fail rate:** the share of deployments that need immediate intervention, like a rollback or hotfix.
- **Deployment rework rate:** the share of deployments that are unplanned and happen because of a production incident.

We can compute them from existing data if we define the events. A deployment is a successful run of a production deploy job, recorded as a GitHub deployment to the `production` environment or a deploy tag. A change is a commit that reached production in that deployment, so lead time is deploy time minus commit time for every commit between the previous and current deploy. One trap: rebasing resets commit times, so for squash or rebase workflows I'd use the pull request's first commit or creation time instead. Failures and rework need the incident tool to record which deployment caused an incident, and which deployments were hotfixes. That link is usually the missing piece, so we'd add a required field.

What I'd push back on is ‘see who's performing’. DORA's own guidance says the metrics apply at the application or service level, warns against comparing very different applications, against competing, and against turning them into goals, because teams will game them. I'd give each team its own trend and use the numbers to find constraints, like slow reviews or flaky deploys, not to rank people.”

</details>

## How it works and why

**Definitions to compute.**

| Metric | Definition (DORA) | Event data |
| --- | --- | --- |
| Change lead time | Time from commit to version control to deployed in production | Commit (or pull request) time; deployment time |
| Deployment frequency | Number of deployments in a period, or time between them | Production deployment events |
| Failed deployment recovery time | Time to recover from a deployment that fails and requires immediate intervention | Incident start and resolution, linked to a deployment |
| Change fail rate | Ratio of deployments that require immediate intervention (rollback or hotfix) | Deployments flagged as failed |
| Deployment rework rate | Ratio of deployments that are unplanned and result from a production incident | Deployments flagged as incident-driven |

DORA's history page explains the move from the original four keys to five, including replacing mean time to restore with failed deployment recovery time.

**Where the data lives.**
- **Git.** Commit times and which commits each deployment contains, as `git log previous..current` between deploy tags or SHAs. Author dates and committer dates differ; rebase and squash rewrite the committer date. For pull-request workflows, use the pull request's creation time or first commit time as the start, and say which.
- **GitHub.** Production deploys as GitHub deployments to the `production` environment, with statuses, or successful runs of the deploy workflow. The deployments REST API lists them per environment.
- **Incident tool.** Incidents with a required “caused by deployment” field and a resolution time. Hotfix and rollback deployments flagged at deploy time, for example with a label or input on the deploy workflow.

**Aggregation.** Use medians and percentiles per service, over rolling windows (for example 30 days), because lead times are skewed. Report counts with every ratio; one failure in two deploys is noise.

**Pitfalls DORA names.**
- Setting metrics as goals (Goodhart's law): “every application must deploy multiple times a day” invites gaming.
- One metric to rule them all.
- Using the industry as a shield.
- Making disparate comparisons: the metrics are for the application or service level, and comparing, say, a mobile app with a mainframe misleads.
- Siloed ownership.
- Competing between teams.

The diagram shows the data flow. Blue is a source, green is processing, purple is the output.

```mermaid
flowchart LR
  G["Git: commits,<br/>deploy tags / SHAs"] -->|"commits per deploy"| J["Join on deployment ID"]
  D["GitHub deployments:<br/>environment = production"] -->|"deploy time, status"| J
  I["Incident tool:<br/>caused-by deployment,<br/>resolved time"] -->|"failure, recovery"| J
  J -->|"per service, rolling 30 days,<br/>medians and counts"| M["Five metrics<br/>per service trend"]
  M -->|"team retros, constraint hunting"| T["Improvement actions"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef proc fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef out fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class G,D,I src
  class J proc
  class M,T out
```

## Worked example

A small script computes change lead time from annotated deploy tags, where the tag's date is the deploy time. It was run on a scratch repository with six commits and three deploy tags with set dates.

```python
"""Change lead time per deploy, from annotated deploy tags (tagger date = deploy time)."""
import subprocess, statistics

def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout.split("\n")

tags = [l.split() for l in git("for-each-ref", "--sort=taggerdate",
        "--format=%(refname:short) %(taggerdate:unix)", "refs/tags/deploy-*") if l]
prev, rows = None, []
for name, ts in tags:
    rng = name if prev is None else f"{prev}..{name}"
    commits = [int(x) for x in git("log", "--format=%ct", rng) if x]
    hrs = [(int(ts) - c) / 3600 for c in commits]
    rows += hrs
    print(f"{name}: {len(commits)} commits, lead time median {statistics.median(hrs):.1f} h, max {max(hrs):.1f} h")
    prev = name
print(f"all changes: n={len(rows)} median {statistics.median(rows):.1f} h; deploys={len(tags)}")
```

Real output:

```text
deploy-2026-12-02T1000: 2 commits, lead time median 22.0 h, max 25.0 h
deploy-2026-12-02T1600: 1 commits, lead time median 5.0 h, max 5.0 h
deploy-2026-12-07T1000: 3 commits, lead time median 73.0 h, max 97.0 h
all changes: n=6 median 22.0 h; deploys=3
```

Reading it: the third deploy waited from Thursday to Monday, so two commits sat for three to four days; that's a batching or release-window constraint to discuss. That deploy also contained `hotfix: e broke login`. If the incident tool links it to the incident caused by commit `e`, change fail rate for the window is 1 in 3 deployments, with the caveat that three deploys are too few to mean much.

The script uses committer time (`%ct`), which rebases rewrite. For pull-request workflows, take the pull request's creation time from the API instead.

## What changes if…

**Follow-up:** “Six months in, one team's deployment frequency tripled, but their change fail rate and rework rate also rose, and other teams complain they ‘split deploys to look good’. What do you do?”

<details>
<summary>Answer</summary>

Look at the metrics together, which is why DORA groups them into throughput and instability with tension between them. More deploys with more failures isn't improvement. Talk to the team before judging. Smaller deploys can be genuine progress, and the instability may come from something else, like missing tests for a new area. If deploys are being split artificially, the fix is to stop using the numbers as a target or ranking, which is what created the incentive. Report per-service trends to the team itself, and ask leadership about outcomes such as reliability and customer impact, not about a deploy count.

**Common mistake:** publishing a league table of teams. It invites gaming, compares unlike services, and turns a diagnostic tool into a performance review. DORA's guidance warns against exactly that.

</details>

## Practice and references

**Exercise:** Pick one service. Write down, in one sentence each, what counts as a deployment, a change, a failed deployment and a recovery, and where each event is recorded today. Mark which ones you can't compute yet.

<details>
<summary>Answer key</summary>

A good set of definitions:
- **Deployment:** a successful run of the production deploy job, recorded as a GitHub deployment to `production` or a deploy tag.
- **Change:** each commit, or each merged pull request, included between the previous and current production deployment.
- **Failed deployment:** a deployment followed by a rollback, hotfix or incident linked to it within an agreed window.
- **Recovery:** the time from the start of that impact to the service being restored, from the incident record.

Most organizations can compute deployment frequency and lead time immediately. Fail rate, rework rate and recovery time usually need a new required field linking incidents and hotfix deploys to deployments. That's the gap to close first. This is a paper exercise with no cost.

</details>

**References**

- Official: [DORA's software delivery performance metrics](https://dora.dev/guides/dora-metrics/) — Reading goal: learn the five metrics, throughput and instability, and the common pitfalls.
- Official: [A history of DORA's software delivery metrics](https://dora.dev/insights/dora-metrics-history/) — Reading goal: understand why the metrics changed from four to five.
- Official: [REST API endpoints for deployments](https://docs.github.com/en/rest/deployments/deployments) — Reading goal: list production deployments and their statuses per environment.
- Official: [git log: commit formatting](https://git-scm.com/docs/git-log) — Reading goal: extract commit times with `--format` and revision ranges.
- Study: [DORA research program](https://dora.dev/research/) — Reading goal: see which capabilities the research links to better delivery performance.

**Related:** [P-011 trunk-based versus GitFlow](../02-practitioner/P-011-trunk-based-versus-gitflow.md) · [L-009 release governance](L-009-release-governance-separation-of-duties.md) · [L-005 finance data freshness SLO](L-005-finance-data-freshness-slo.md)
