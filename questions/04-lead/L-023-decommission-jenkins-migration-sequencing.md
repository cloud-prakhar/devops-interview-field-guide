# L-023 · Sequence a Jenkins decommission without stalling delivery

> “The decision is made: we're leaving Jenkins for GitHub Actions. There are 400 jobs, a quarter with no clear owner, and our auditors need build records for seven years. Leadership wants Jenkins switched off in nine months. How do you sequence it, and how do you know when you can actually turn it off?”

**ID:** L-023 · **Band:** Lead · **Technology:** Jenkins · **Style:** Decision · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Reliability, Security, Cost · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Inventory and retire first.** A large share of jobs are dead, and deleting them is the cheapest migration.
- **Waves ordered by risk and learning.** Easy, high-volume pipelines prove the platform first, production deploys come after the patterns are proven, and the hard tail goes last with dedicated help.
- **Shared building blocks before mass migration:** reusable workflows, runners with the right network access, and OpenID Connect (OIDC) cloud access. Otherwise 400 teams each reinvent them.
- **Clear exit criteria per job and for Jenkins as a whole.** These include record retention, credential rotation and a read-only period.
- **Time-boxed parallel running,** a freeze on new Jenkins jobs, and a visible burndown. You manage the cost of running two systems.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run it as a programme with five phases.

**Month 1: inventory and freeze.**
- Export every job with its owner, last build, build volume, whether it deploys to production and which plugins it uses.
- Run GitHub Actions Importer's audit to classify conversion difficulty.
- Freeze new Jenkins jobs: anything new starts on Actions.
- Anything with no owner, or no build in 90 days, is announced for retirement, disabled after 30 days, and archived. That alone usually removes 20–30%.

**Months 1–2: the platform.**
- Build reusable workflows for our main build types.
- Set up runners that can reach the private network, and OIDC roles per environment.
- Set up secrets handling and a central compliance check.

Teams shouldn't migrate before these exist.

**Months 2–4, wave 1:** easy, high-volume, non-production pipelines. They prove the runners at load and the reusable workflows.

**Months 4–7, wave 2:** production deploys and partial conversions. Each runs in parallel on both systems for two weeks, and we compare results before Jenkins is disabled for that job.

**Months 7–9, wave 3:** the hard tail, with a small embedded team: scripted pipelines, unusual plugins, on-premises integrations.

**Exit criteria for Jenkins as a whole:**
- zero builds for 30 days;
- build records exported to our seven-year archive and a restore tested;
- every credential Jenkins held rotated;
- 60 days read-only;
- then shutdown and a final backup kept under the retention policy.

I'd publish a weekly burndown by team, so leadership sees progress and I can see who needs help.”

</details>

## How it works and why

**Why retire first.** Large Jenkins installations accumulate jobs nobody runs: proofs of concept, jobs for retired services, copies of copies. Migrating them wastes effort and carries their old credentials forward. Use evidence (last build date, build count, owner) and announce before disabling. Archived configuration and history mean a mistake is recoverable.

**Ordering the waves.**

| Wave | What | Why this order |
| --- | --- | --- |
| 0 — retire | No owner or no builds in 90 days | Cheapest reduction in scope |
| 1 — easy | Supported by the importer, no production deploys | Proves runners, templates and support at volume with low risk |
| 2 — partial or production | Partial conversions, deploy pipelines | Uses proven patterns; needs parallel runs and OIDC roles |
| 3 — hard | Unsupported constructs, unknown plugins, scripted shared libraries | Needs dedicated engineers; learn from waves 1–2 first |

GitHub Actions Importer can `audit` a Jenkins server to classify pipelines, `forecast` runner usage from past builds, and `dry-run` a conversion. Its docs list scripted pipelines, secrets, self-hosted runners and unknown plugins as manual work. That list is why wave 3 needs people, not just tooling.

**Platform before migration.** If the first teams to migrate must each solve runner network access, cloud credentials and compliance checks, they will solve them differently. Build these once:
- reusable workflows ([S-016](../03-senior/S-016-central-reusable-deploy-workflow-with-oidc.md));
- runners with isolation ([S-013](../03-senior/S-013-self-hosted-runner-isolation-design.md));
- governance ([L-013](L-013-github-actions-governance-for-300-repositories.md)).

**Parallel running, time-boxed.** For deploy pipelines:
1. Run the new workflow alongside Jenkins with deployment disabled, comparing artifacts and test results.
2. Flip the deployment over.
3. Disable the Jenkins job. Disable, don't delete, so you can roll back.

Without a time limit, parallel running becomes permanent and you pay for both systems.

**Records and credentials.** Find out exactly what the auditors need: usually who built what, from which commit, when, and with what approvals. It is rarely every console log. Export that from Jenkins into durable storage you control, and test a retrieval. Every secret Jenkins stored must be treated as exposed to Jenkins administrators and plugins. Rotate them as each team migrates, not at the end.

```mermaid
flowchart LR
  I["Inventory + freeze<br/>new jobs"] -->|"no owner / idle 90d"| W0["Wave 0: retire<br/>disable, archive"]
  I -->|"audit + forecast"| P["Platform: reusable workflows,<br/>runners, OIDC, compliance"]
  P -->|"proves patterns"| W1["Wave 1: easy,<br/>high volume"]
  W1 -->|"parallel run, then disable job"| W2["Wave 2: production,<br/>partial conversions"]
  W2 -->|"embedded team"| W3["Wave 3: hard tail"]
  W3 -->|"exit criteria met"| X["Read-only 60 days,<br/>export records, rotate secrets,<br/>shut down"]
  classDef plan fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef wave fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef done fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef retire fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class I,P plan
  class W1,W2,W3 wave
  class W0 retire
  class X done
```

The diagram shows inventory and platform work (purple) feeding the migration waves (blue). Retirement (red) runs from the start, and shutdown (green) happens only after the exit criteria are met.

## Worked example

**A wave planner** run on an illustrative inventory. The jobs and numbers are invented; the script and its output are real. In practice the CSV comes from the Jenkins API joined with the importer's audit.

```text
job,owner,last_build_days,builds_30d,importer_status,deploys_prod,unknown_plugins
web-frontend,team-web,0,412,supported,yes,0
payments-api,team-pay,1,188,partial,yes,1
report-batch,team-data,3,30,partial,no,0
legacy-erp-sync,,210,0,unsupported,no,2
mobile-build,team-mobile,0,640,supported,no,0
infra-nightly,team-platform,0,30,unsupported,yes,3
docs-site,team-docs,12,6,supported,no,0
old-poc-ml,,400,0,supported,no,0
```

```python
"""Assign Jenkins jobs to migration waves from an inventory CSV.
Wave 0 = retire (no owner or no builds in 90 days), 1 = easy and low risk,
2 = partial conversion or production deploys, 3 = unsupported or unknown plugins."""
import csv, sys
from collections import defaultdict

def wave(r):
    if not r["owner"] or int(r["last_build_days"]) > 90:
        return 0
    if r["importer_status"] == "unsupported" or int(r["unknown_plugins"]) > 1:
        return 3
    if r["importer_status"] == "partial" or r["deploys_prod"] == "yes":
        return 2
    return 1

waves = defaultdict(list)
for r in csv.DictReader(open(sys.argv[1])):
    waves[wave(r)].append((r["job"], int(r["builds_30d"])))
names = {0: "retire", 1: "easy", 2: "partial/prod", 3: "hard"}
for w in sorted(waves):
    jobs = waves[w]
    print(f"wave {w} ({names[w]}): {len(jobs)} jobs, {sum(b for _, b in jobs)} builds/30d -> "
          + ", ".join(j for j, _ in jobs))
```

```text
$ python3 plan_waves.py inventory.csv
wave 0 (retire): 2 jobs, 0 builds/30d -> legacy-erp-sync, old-poc-ml
wave 1 (easy): 2 jobs, 646 builds/30d -> mobile-build, docs-site
wave 2 (partial/prod): 3 jobs, 630 builds/30d -> web-frontend, payments-api, report-batch
wave 3 (hard): 1 jobs, 30 builds/30d -> infra-nightly
```

Wave 1 carries half the build volume with two easy jobs. That's what proves the runners under real load early. `legacy-erp-sync` has unsupported constructs but no owner and no builds in 210 days, so it is retired, not migrated.

**Exit checklist for switching Jenkins off** (each item has an owner and evidence):

| Criterion | Evidence |
| --- | --- |
| No builds for 30 days | Build history query shows zero |
| Records exported to archive, retrieval tested | Sample retrieval for a 2-year-old release |
| All Jenkins credentials rotated | Credential list with rotation date for each |
| Webhooks and integrations removed | Repository webhook scan shows none pointing at Jenkins |
| Read-only for 60 days with no access requests unresolved | Authorization set to read only; request log |
| Final backup stored under retention policy | Backup ID and restore test |

## What changes if…

**Follow-up:** “Six months in, 85% is migrated, but wave 3 has stalled: twelve teams say their pipelines are ‘too special’, and the deadline is in three months. What do you do?”

<details>
<summary>Answer</summary>

Make the remaining work concrete:
1. **Go through every pipeline with its team.** Write down what actually blocks it: an on-premises system, a scripted library, a plugin with no equivalent.
2. **Group the blockers.** Usually there are three or four shared problems, such as runner network access to one data centre or a deployment library. Have the platform team solve each once, as a reusable workflow or action.
3. **Embed an engineer** with the hardest teams for a few weeks.
4. **Re-plan the date honestly.** Shrink Jenkins to a small, isolated, read-mostly controller for the last few pipelines, with a named owner and an end date. That is better than keeping the whole old platform.

Report this to leadership with the remaining cost of running both systems. The decision about extra people versus a later date is theirs, made with numbers.

**Common mistake:** letting the deadline pass quietly with Jenkins half-alive and nobody owning it. An unpatched, unowned controller holding old credentials is worse than either system.

</details>

## Practice and references

**Exercise:** Extend `plan_waves.py` to flag jobs that deploy to production but have no owner. Those shouldn't be silently retired. Rerun it on the sample inventory with one row added: `prod-hotfix,,120,0,supported,yes,0`.

<details>
<summary>Answer key</summary>

Add a check before the wave-0 rule:

```python
    if r["deploys_prod"] == "yes" and not r["owner"]:
        return -1   # escalate: production pipeline with no owner
```

Name it `-1: "escalate"` in `names`. With the extra row, the output adds a line `wave -1 (escalate): 1 jobs, 0 builds/30d -> prod-hotfix`, and wave 0 is unchanged.

The point: retirement rules must not delete the one pipeline that fixes production at 3 a.m. Unowned production paths get escalated to a service owner, not disabled.

It runs locally at no cost.

</details>

**References**

- Official: [Migrating from Jenkins with GitHub Actions Importer](https://docs.github.com/en/actions/tutorials/migrate-to-github-actions/automated-migrations/jenkins-migration) — Reading goal: learn the audit, forecast, dry-run and migrate commands and the manual-migration limits.
- Official: [Backing up and restoring Jenkins](https://www.jenkins.io/doc/book/system-administration/backing-up/) — Reading goal: know what to keep in the final backup, including the controller key.
- Official: [Managing plugins](https://www.jenkins.io/doc/book/managing/plugins/) — Reading goal: inventory installed plugins and their versions.
- Official: [Reusing workflow configurations](https://docs.github.com/en/actions/concepts/workflows-and-actions/reusing-workflow-configurations) — Reading goal: choose reusable workflows or composite actions for shared pipeline steps.
- Study: [Migrating from Jenkins to GitHub Actions](https://docs.github.com/en/actions/tutorials/migrate-to-github-actions/manual-migrations/migrate-from-jenkins) — Reading goal: compare Jenkins and Actions concepts for the manual tail.

**Related:** [S-024 should we migrate from Jenkins to GitHub Actions?](../03-senior/S-024-migrate-jenkins-to-github-actions.md) · [L-013 GitHub Actions governance for 300 repositories](L-013-github-actions-governance-for-300-repositories.md) · [L-022 Jenkins controller outage](L-022-jenkins-controller-outage-blocking-releases.md)
