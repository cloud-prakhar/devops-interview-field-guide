# S-009 · Monorepo or many repositories: how would you decide for twelve services?

> “We have twelve services in twelve GitHub repositories. Shared library changes take a week of pull requests across repos, and the team lead wants to move everything into one repository. Others worry about slow CI and ownership. How would you decide, and what would make either option work?”

**ID:** S-009 · **Band:** Senior · **Technology:** Git and GitHub · **Style:** Decision · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Performance · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You decide from **how the code changes together**: count cross-repository changes, release coupling and shared-library churn, instead of following fashion.
- You know what a monorepo **needs to be safe**: path-filtered CI, ownership per directory with CODEOWNERS, partial checkout for large trees, and independent deploys per service.
- You know what a polyrepo **needs to be safe**: versioned shared libraries, automated dependency updates, and contract tests between services.
- You give a recommendation with a **reversible, staged migration** and success measures.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start from data. Over the last quarter, how many changes touched more than one repository, and how long did they take end to end? If a third of our work is coordinated changes to a shared library and its consumers, the repository boundary is in the wrong place, and a monorepo will pay off. If services rarely change together, separate repositories are fine and the fix is better library versioning.

Say the data shows heavy coupling. A monorepo can work, but only with four guardrails. First, CI that only runs what changed, using `paths` filters in GitHub Actions, or a build tool that understands the dependency graph. Second, ownership: a CODEOWNERS file so each directory needs review from its team. Third, each service still deploys on its own, so one team's broken build doesn't block another team's release. Fourth, if the repository gets big, sparse checkout so people and CI fetch only what they need.

I'd migrate in stages: move the shared library and its two heaviest consumers first, keeping their history, measure lead time and CI minutes for a month, then decide on the rest. If it doesn't help, we've only moved three repos.”

</details>

## How it works and why

**What each layout optimises.**

| Concern | Monorepo | Many repositories |
| --- | --- | --- |
| Change across services and a shared library | One pull request, one review, atomic | Several pull requests; release the library, then bump each consumer |
| Ownership and access | Needs CODEOWNERS and, if required, push rules to protect paths | Natural: repository permissions per team |
| CI cost and speed | Needs change detection, or every commit builds everything | Each repository builds only itself |
| Version skew | Everyone uses the library at `main` | Consumers may lag several versions behind |
| Tooling scale | Large clones; may need sparse or partial checkout | Many small repositories; more repo-level configuration to keep consistent |

Neither layout is better in general. The deciding factor is how often code in different places must change together, and how much tooling you are willing to run.

**Monorepo guardrails on GitHub.**
- **Path filters.** In workflow syntax, `on.push.paths` and `on.pull_request.paths` (or `paths-ignore`) make a workflow run only when matching files change. If you also use branch filters, the workflow runs only when both match.
- **Ownership.** A `CODEOWNERS` file maps paths to people or teams. With branch protection or rulesets requiring code-owner review, changes to `services/payments/` need the payments team's approval.
- **Path protection.** Push rulesets can **restrict file paths**, blocking commits that change specified paths from being pushed. GitHub's docs say push rulesets are available on the GitHub Team plan for internal and private repositories. Use them for genuinely sensitive paths such as deployment configuration.
- **Working with a large tree.** `git sparse-checkout` in **cone mode** limits the working tree to chosen directories. It works by directory, so pattern matching is fast. Combine it with a partial clone (`--filter=blob:none`) so CI fetches file contents only when needed.

**Polyrepo guardrails.** Publish the shared library with semantic versions, automate updates in consumers (for example with Dependabot), and add contract tests so a library change is checked against consumers before release.

The diagram shows how a library change flows in each layout. Amber is the waiting, blue is CI, green is the merged result.

```mermaid
flowchart TB
  subgraph Mono["Monorepo: one pull request"]
    M1["Change libs/auth plus orders and billing"] -->|"paths filter selects 3 jobs"| M2["CI: libs, orders, billing only"]
    M2 -->|"CODEOWNERS: 3 team approvals"| M3["Merge once, deploy services separately"]
  end
  subgraph Poly["Many repositories: chained pull requests"]
    P1["PR to auth-lib, release v2.4.0"] -->|"Wait for release"| P2["PR to orders: bump to v2.4.0"]
    P1 -->|"Wait for release"| P3["PR to billing: bump to v2.4.0"]
    P2 -->|"Separate CI and review"| P4["Merged days apart"]
    P3 -->|"Separate CI and review"| P4
  end
  classDef wait fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ci fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef done fill:#dcfce7,stroke:#15803d,color:#14532d
  class M1,P1,P2,P3 wait
  class M2 ci
  class M3,P4 done
```

## Worked example

**Measure the coupling first** (a local, read-only script over the organisation's recent pull requests, using the GitHub CLI; replace `<your-org>`):

```bash
gh search prs --owner <your-org> --merged --merged-at ">=2026-09-22" \
  --json repository,title,url --limit 1000 > prs.json
# Then group by a shared ticket ID in the title to count changes that spanned repositories
```

Illustrative findings for one quarter:

| Measure | Value |
| --- | --- |
| Changes that needed pull requests in 2+ repositories | 38% |
| Median time from first to last pull request in such a change | 6.5 days |
| Repositories pinned more than 2 versions behind `auth-lib` | 7 of 11 |

That is strong evidence for moving at least the library and its tightest consumers together.

**Path-filtered workflow** in the monorepo:

```yaml
name: orders
on:
  pull_request:
    paths:
      - "services/orders/**"
      - "libs/auth/**"
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          sparse-checkout: |
            services/orders
            libs/auth
      - run: make -C services/orders test
```

**Ownership:**

```text
# .github/CODEOWNERS
/services/orders/   @<your-org>/orders-team
/services/billing/  @<your-org>/billing-team
/libs/auth/         @<your-org>/platform-team
```

**Migration with history** (on a scratch clone; nothing is pushed until reviewed): `git filter-repo --to-subdirectory-filter services/orders` on a copy of the orders repository, then `git merge --allow-unrelated-histories` into the monorepo. Archive the old repository read-only, with a README pointing to the new path.

## What changes if…

**Follow-up:** “A required status check in branch protection is called ‘orders / test’. With path filters, it doesn't run on a docs-only change, and the pull request can't merge. How do you fix it?”

<details>
<summary>Worked answer</summary>

A workflow skipped by a `paths` filter never reports its check, so a required check stays pending. Options: make the required check a single aggregator job that always runs and succeeds when the relevant per-service jobs either passed or were legitimately skipped; or run change detection inside an always-triggered workflow (a first job computes which services changed, and later jobs use `if:` conditions; GitHub documents that a job skipped by its `if:` condition reports “Success” and doesn't block a required check). Avoid creating a duplicate “dummy” workflow with the same name, because it's fragile and easy to get wrong.

**Common mistake:** moving to a monorepo and keeping “build everything on every push”. CI time grows with every service you move, developers wait longer, and the move gets blamed for a problem caused by missing change detection.

</details>

## Practice and references

**Exercise:** In a local scratch repository, create `services/a`, `services/b` and `libs/common`. Write a workflow file whose `paths` filters run tests for `a` when either `services/a/**` or `libs/common/**` changes. Then use `git sparse-checkout set services/a libs/common` in a second clone and confirm only those directories are present.

<details>
<summary>Answer key</summary>

The workflow needs `on.pull_request.paths: ["services/a/**", "libs/common/**"]`. You can't run it without pushing, so check it by reading: list a few example changed-file sets and say whether the workflow triggers (a docs-only change: no; `libs/common/x.py`: yes). For sparse checkout, `git clone --no-checkout <path> c2 && cd c2 && git sparse-checkout set services/a libs/common && git checkout main` should leave only those two directories plus top-level files, because cone mode includes files in the root directory. `git sparse-checkout list` prints the two directories.

</details>

**References**

- Official: [Workflow syntax for GitHub Actions — paths and paths-ignore](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — Reading goal: learn how path filters combine with branch filters.
- Official: [About code owners](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners) — Reading goal: learn the CODEOWNERS syntax and how it works with required reviews.
- Official: [Available rules for rulesets — restrict file paths](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) — Reading goal: see which push rules exist and which plans support them.
- Official: [git-sparse-checkout](https://git-scm.com/docs/git-sparse-checkout) — Reading goal: understand cone mode and why it is the recommended mode.
- Official: [Troubleshooting required status checks — handling skipped but required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks) — Reading goal: learn which check states satisfy a requirement and why path-filtered workflows stay pending.
- Study: [git-clone — partial clone with --filter](https://git-scm.com/docs/git-clone) — Reading goal: combine partial clone with sparse checkout for large repositories.

**Related:** [F-001 merge versus squash on GitHub](../01-foundations/F-001-merge-vs-squash-on-github.md) · [P-009 find a regression with git bisect](../02-practitioner/P-009-find-a-regression-with-git-bisect.md)
