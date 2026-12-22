# P-011 · Trunk-based development or GitFlow?

> “Your team uses GitFlow: `develop`, `release/*`, `hotfix/*` and long-lived feature branches. Releases take two weeks of merging and stabilising. A new lead wants trunk-based development. How would you decide, and what has to be true before you switch?”

**ID:** P-011 · **Band:** Practitioner · **Technology:** Git and GitHub · **Style:** Decision · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Reliability · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You decide from **how the software ships**: one continuously deployed version, or several versioned releases supported at the same time.
- You can explain the cost of **long-lived branches**: big merges, integration phases, code freezes and late bugs.
- You know what trunk-based development **needs**:
  - small changes merged at least daily;
  - fast, reliable automated tests;
  - feature flags to hide unfinished work;
  - quick review.
- You name the **guardrails** on GitHub: required checks, rulesets, and a merge queue when many changes land at once.
- You propose a **migration path** and a way to measure whether it worked, not a big-bang switch.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with what we ship. GitFlow was designed for explicitly versioned software where several versions are supported at once. Its author added a note in 2020 saying that for continuously delivered web apps a simpler workflow is a better fit. If we deploy one web service, our two weeks of merging is a symptom of long-lived branches, and trunk-based development addresses exactly that. If we ship an on-premises product with three supported versions, we probably still need release branches, though we can still shorten feature branches.

Assuming a continuously deployed service, I'd go trunk-based with short-lived branches: each change is a pull request that lives less than a day or two and merges to `main` behind required checks. DORA's guidance is three or fewer active branches, merging to trunk at least daily, and no code freezes.

That only works if some things are true first. CI must be fast and trustworthy, so people aren't afraid to merge. Unfinished features hide behind feature flags rather than living on branches. Reviews happen within hours. And `main` is protected with a ruleset requiring the checks, plus a merge queue if many PRs land at once.

I'd migrate in steps: protect `main` and fix the slow, flaky tests; introduce flags; stop creating new long-lived feature branches; then retire `develop` once releases come from `main`. I'd measure lead time, deployment frequency and change failure rate before and after to see if it helped.”

</details>

## How it works and why

**GitFlow in brief.**
- Long-lived branches: `main` (released code) and `develop` (integration).
- Short-lived but often lengthy branches:
  - `feature/*` from `develop`;
  - `release/*` for stabilising a version;
  - `hotfix/*` from `main`.

Changes move by merges between them. This suits software with **explicit versions** and **several supported releases**. Driessen's 2020 note on the original post says it fits less well when teams continuously deliver one version, and suggests a simpler workflow such as GitHub flow.

**Trunk-based development.** Everyone integrates into one branch (trunk, usually `main`) in small batches. The DORA capability page describes it as dividing work into small batches and merging “at least once (and potentially several times) a day”. It contrasts this with feature branches that last days and need “code lock” or “code freeze” periods, because large merges introduce bugs. Releases come from trunk, either directly or from short-lived release branches cut from it.

**Why long-lived branches hurt.** Merge pain grows with how far branches drift. Two weeks of parallel work means conflicts, retesting and surprises at the end. Small, frequent merges keep each conflict small and each failing change easy to find and revert.

**What trunk-based needs.**

| Prerequisite | Why | GitHub feature or practice |
| --- | --- | --- |
| Fast, reliable CI | People merge often only if checks are quick and trusted | Required status checks; quarantine flaky tests |
| Protected `main` | Nothing lands without passing checks and review | Rulesets: require PR, checks, linear history |
| Feature flags | Unfinished work is merged but switched off | A flag service or config; remove flags after release |
| Quick review | A PR waiting two days becomes a long-lived branch | Small PRs, review SLAs, CODEOWNERS |
| Merge safety at volume | Many PRs passing alone can break together | Merge queue (workflows trigger on `merge_group`) |

**When GitFlow-like branches still make sense.** Versioned products such as libraries, mobile apps in store review, or on-premises software with long support. There, keep `release/x.y` branches for maintenance and cherry-pick fixes, but keep feature branches short and integrate into `main` daily.

The diagram compares the two flows. Red shows where merge risk accumulates; green shows small, continuous integration.

```mermaid
flowchart LR
  subgraph GF["GitFlow"]
    F1["feature/* lives for weeks"] -->|"big merge"| DV["develop"]
    DV -->|"cut and stabilise"| RB["release/*<br/>code freeze"]
    RB -->|"merge"| M1["main: release"]
  end
  subgraph TB["Trunk-based"]
    S1["short PR, under a day"] -->|"required checks + merge queue"| M2["main"]
    S2["short PR, flag off"] -->|"required checks + merge queue"| M2
    M2 -->|"deploy from main"| P["production"]
  end
  classDef risk fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef br fill:#dbeafe,stroke:#2563eb,color:#172554
  class F1,RB risk
  class DV,M1 br
  class S1,S2,M2,P ok
```

## Worked example

A migration plan for a team of 12 deploying one web service. The numbers are illustrative.

| Week | Step | Exit check |
| --- | --- | --- |
| 1–2 | Measure the baseline: lead time from first commit to production, deploys per week, change failure rate. Make CI under 10 minutes by caching and splitting tests; quarantine the five flakiest tests. | Median CI time under 10 minutes; flaky failure rate under 2% |
| 3 | Add a ruleset on `main`: require PRs, one approval, the `build` and `test` checks, and linear history. Turn on a merge queue. | No direct pushes; queue merging green |
| 4–5 | Add a feature-flag library; new features merge behind flags. No new `feature/*` branch may live longer than 2 days (reported, not blocked). | Median PR age under 1 day |
| 6 | Release from `main` by tag. Stop merging into `develop`; merge it into `main` one last time and archive it. | One active long-lived branch |
| 10 | Compare with the baseline. | Lead time and deploy frequency improved; change failure rate not worse |

A workflow that runs for both pull requests and the merge queue, so required checks report in both places:

```yaml
on:
  pull_request:
  merge_group:

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: make test
```

## What changes if…

**Follow-up:** “Product says some features can't be visible until marketing announces them in three weeks. Doesn't that force a long-lived branch?”

<details>
<summary>Answer</summary>

No. Merge the code continuously behind a **release flag** that's off in production. The code is integrated, tested and deployed every day, but hidden. On launch day you switch the flag on, which is faster and safer than a big merge, and you can switch it off again if something goes wrong. Plan to remove the flag and the old code path soon after launch, because old flags pile up as hidden complexity.

**Common mistake:** keeping the feature on a branch “just for three weeks”. By then `main` has moved on, the merge is large and risky, and it lands on launch day, which is the worst possible time.

</details>

## Practice and references

**Exercise:** Your company ships (a) a public web API deployed several times a day, and (b) a desktop agent installed by customers, with versions 4.x and 5.x both supported. Propose a branching strategy for each, and list the GitHub settings you'd use.

<details>
<summary>Answer key</summary>

(a) Trunk-based: short-lived PR branches into `main`; a ruleset requiring PRs, reviews and checks; a merge queue; feature flags; deploy from `main`. (b) Trunk-based for development plus maintenance branches `release/4.x` and `release/5.x`. Fixes land on `main` first and are cherry-picked to the supported release branches; releases are tagged from those branches. Rulesets protect `main` and `release/*`, and checks run on both. GitFlow's `develop` branch isn't needed in either case. Nothing needs to be created to answer this.

</details>

**References**

- Official: [DORA: Trunk-based development](https://dora.dev/capabilities/trunk-based-development/) — Reading goal: read the three practices, the common pitfalls, and how to measure progress.
- Official: [GitHub flow](https://docs.github.com/en/get-started/using-github/github-flow) — Reading goal: follow the lightweight branch-and-pull-request workflow.
- Official: [Managing a merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue) — Reading goal: see how a merge queue tests changes together and why workflows need the `merge_group` trigger.
- Official: [git-cherry-pick](https://git-scm.com/docs/git-cherry-pick) — Reading goal: move fixes from `main` to maintenance branches.
- Study: [A successful Git branching model (with the 2020 note)](https://nvie.com/posts/a-successful-git-branching-model/) — Reading goal: read GitFlow's design and its author's advice on when not to use it.
- Study: [Feature Toggles (aka Feature Flags)](https://martinfowler.com/articles/feature-toggles.html) — Reading goal: understand release toggles and why they should be short-lived.

**Related:** [F-002 cherry-pick a release fix](../01-foundations/F-002-cherry-pick-a-release-fix.md) · [P-010 recover after a bad force-push](P-010-recover-after-a-bad-force-push.md)
