# L-013 · Govern GitHub Actions across 300 repositories without blocking teams

> “We have 300 repositories with their own GitHub Actions workflows. Some use unpinned third-party actions, some have write-all tokens, a few deploy with long-lived cloud keys, and security wants a mandatory scan on every production repository. Design the governance model: what's enforced centrally, what teams own, and how you roll it out.”

**ID:** L-013 · **Band:** Lead · **Technology:** GitHub Actions · **Style:** Architecture · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Architecture · **Also:** Git and GitHub · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You split governance into layers:
  - **organization policies** that apply to every workflow;
  - a **paved road** of templates and reusable workflows that makes the right thing easy;
  - **rulesets** that enforce checks on production repositories;
  - **visibility** to measure compliance.
- You use classification (repository **custom properties**) so rules target the right repositories without per-repository settings.
- You know the useful org-level switches:
  - allowed actions and pinning or lockfile policies;
  - default `GITHUB_TOKEN` permissions;
  - workflow execution protections;
  - OIDC subject templates.
- You understand the limits:
  - a required status check name alone doesn't prove *which* workflow produced it;
  - lockfiles and some policies depend on plan.
- You roll out in stages with an **exception process**, and measure adoption instead of announcing a deadline.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd build four layers, from least to most intrusive.

First, organization policies that cost teams nothing:
- default `GITHUB_TOKEN` to read-only;
- stop Actions from approving pull requests;
- an allowed-actions list of GitHub's own actions plus reviewed third parties;
- block risky triggers like `pull_request_target` with workflow execution protections;
- an organization OIDC subject template.

Second, the paved road. The platform team owns reusable workflows for build, scan and deploy, versioned by tag, plus workflow templates in the org's `.github` repository that call them. New repositories start compliant; old ones migrate when it's easy.

Third, enforcement where it matters. Repositories carry custom properties, like `tier=production`. An organization ruleset targets `tier=production` and requires pull requests, CODEOWNERS review and required status checks, including the security scan job. Code owners for `.github/workflows` include the platform team, so nobody quietly removes the scan.

Fourth, visibility: a nightly inventory of every workflow, the actions it uses, its permissions and whether it calls the paved-road workflows, published as a scorecard per team.

Rollout: policies first in audit or evaluate modes where available, then templates, then rulesets on production repositories after teams have passed the checks for two weeks. Exceptions go through a short documented request with an expiry date. Success is measured as the percentage of production repositories on the paved road, and zero long-lived cloud keys.”

</details>

## How it works and why

**Layer 1: organization policies.** Settings under Actions for the whole organization:
- **Allowed actions and reusable workflows.** GitHub's, verified creators', and patterns you list (`octo-org/*`, `!octo-org/bad@*`). Optionally require full-length SHA pins; with GitHub Enterprise Cloud, workflow dependency lockfiles and a “Require lockfile” policy cover transitive actions too ([S-015](../03-senior/S-015-actions-supply-chain-pinning-and-attestations.md)).
- **Workflow permissions.** The default `GITHUB_TOKEN` can be read-only for contents and packages (the restricted setting); workflows request more per job. A separate switch stops `GITHUB_TOKEN` from creating or approving pull requests.
- **Workflow execution protections.** Actions policies with actor rules (who can trigger workflows) and event rules (which events may run). GitHub already blocks `pull_request_target` in public repositories by default.
- **Runner groups** for self-hosted runners per trust level ([S-013](../03-senior/S-013-self-hosted-runner-isolation-design.md)).
- **OIDC.** An organization-level subject template (for example including `job_workflow_ref`), and repository custom properties can appear in OIDC tokens as `repo_property_*` claims, so cloud trust policies can say “only production-tier repositories” ([S-016](../03-senior/S-016-central-reusable-deploy-workflow-with-oidc.md)).

**Layer 2: the paved road.**
- **Reusable workflows** in a platform repository (`build.yml`, `scan.yml`, `deploy.yml`), versioned with protected tags.
- **Workflow templates** in the organization's `.github` repository, under `workflow-templates/`, which appear when someone creates a new workflow. Templates call the reusable workflows, so a team's file is short and stays current when the platform releases a new version.

**Layer 3: rulesets on production repositories.** Organization rulesets can target repositories by custom property (`repository_property` condition). For `tier=production`, require pull requests with code owner review, block force pushes, and require status checks. A required status check is matched by its **context name**, optionally from a specific integration (`integration_id`). For Actions, that means “a job with this name, reported by GitHub Actions”. A repository's own workflow could create a job with the same name, so pair the check with CODEOWNERS on `.github/workflows/` and review, and audit that the check comes from the paved-road workflow. For code scanning specifically, the **Require code scanning results** rule checks the tool's results directly.

**Layer 4: visibility.** Inventory every repository's `.github/workflows` through the API or code search: actions and refs used, `permissions:` blocks, triggers, use of the paved road, secrets referenced. Publish it per team. Stream the audit log for workflow and policy changes.

**Exceptions.** Some teams will need an action not on the list or a broader token. A lightweight request (what, why, until when) reviewed by platform and security, recorded and expiring, keeps the system credible. Without it, teams route around the rules.

The diagram shows the layers. Blue is policy, green is the paved road, red is enforcement, purple is visibility.

```mermaid
flowchart TB
  P["Org policies:<br/>allowed actions, SHA or lockfile,<br/>read-only token, execution protections,<br/>OIDC template"] -->|"apply to all workflows"| R["300 repositories"]
  T["Paved road:<br/>workflow templates in .github<br/>calling reusable build/scan/deploy"] -->|"adopted by teams"| R
  C["Custom property<br/>tier=production"] -->|"targets"| S["Org ruleset:<br/>PR + CODEOWNERS,<br/>required checks, code scanning"]
  S -->|"enforced on"| R
  R -->|"nightly inventory,<br/>audit log stream"| V["Scorecard per team,<br/>exceptions with expiry"]
  classDef pol fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef road fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef enf fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef vis fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class P pol
  class T road
  class C,S enf
  class R,V vis
```

## Worked example

**An organization ruleset for production repositories** (REST API body; names are placeholders, field names from GitHub's organization rules API):

```json
{
  "name": "production-repos",
  "target": "branch",
  "enforcement": "evaluate",
  "conditions": {
    "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] },
    "repository_property": {
      "include": [{ "name": "tier", "property_values": ["production"] }],
      "exclude": []
    }
  },
  "rules": [
    { "type": "non_fast_forward" },
    { "type": "pull_request", "parameters": {
        "required_approving_review_count": 1,
        "require_code_owner_review": true,
        "dismiss_stale_reviews_on_push": true,
        "require_last_push_approval": true,
        "required_review_thread_resolution": false } },
    { "type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": false,
        "required_status_checks": [ { "context": "platform / security-scan" } ] } }
  ]
}
```

`evaluate` mode (available only with GitHub Enterprise) records what would fail without blocking; switch to `active` once teams pass. Without it, start with `active` on a pilot group.

**CODEOWNERS** in each production repository:

```text
/.github/workflows/  @<your-org>/platform-team @<your-org>/security-team
```

**An inventory query** across the organization (GitHub CLI, run locally; repository names come from the API):

```text
$ gh repo list <your-org> --limit 1000 --json name -q '.[].name' | while read r; do
    gh api "repos/<your-org>/$r/contents/.github/workflows" -q '.[].name' 2>/dev/null |
      sed "s|^|$r |"
  done > inventory.txt
```

A second pass downloads each file and extracts `uses:` lines, `permissions:` and `on:` triggers into a table: repository, workflow, action and ref, pinned or not, default permissions, calls paved road or not.

**Illustrative scorecard after one quarter:**

| Measure | Start | After 1 quarter |
| --- | --- | --- |
| Production repositories on paved-road deploy | 12% | 71% |
| Workflows with default write-all token | 140 | 9 (exceptions with expiry) |
| Repositories with long-lived cloud keys in secrets | 38 | 6 |
| Unpinned third-party action references | 610 | 0 (policy enforced) |

## What changes if…

**Follow-up:** “A team says the mandatory scan adds eight minutes to every pull request and they're going to work around it. How do you respond?”

<details>
<summary>Answer</summary>

Treat it as a product problem, not a compliance problem. Measure the scan; often it can run incrementally on changed files, run in parallel with tests, or cache its database. Make the platform team own the speed of the paved-road workflows, with a target such as “scan adds no more than two minutes at the 90th percentile”. Meanwhile give the team a time-boxed exception if the delay really blocks them. Explain the risk the scan covers, and ask what would make it acceptable.

**Common mistake:** enforcing a slow central check and punishing workarounds. Teams will find gaps in any rule set; governance only works when the paved road is also the fastest road.

</details>

## Practice and references

**Exercise:** For an organization you know, write the four layers as a one-page table: for each layer, list two controls, who owns them, and how you'd measure compliance. Mark which controls need a specific GitHub plan.

<details>
<summary>Answer key</summary>

| Layer | Example controls | Owner | Measure |
| --- | --- | --- | --- |
| Org policies | Read-only default token; allowed-actions list with SHA policy | Platform + security | Policy settings; count of blocked runs |
| Paved road | Reusable deploy workflow; workflow templates | Platform team | % of repositories calling them |
| Rulesets | Production ruleset with required scan; CODEOWNERS on workflows | Platform + repository admins | Rule insights; bypass events |
| Visibility | Nightly inventory; audit log stream | Platform | Scorecard trend |

Plan-dependent items to flag:
- **GitHub Enterprise only:** rulesets in Evaluate mode; lockfiles and the audit log API with Git events are listed for Enterprise Cloud.
- **Other plans:** check the rulesets and environments docs for which rules your plan offers on private repositories.

Reviewing settings is free; changes on a real organization should follow its change process.

</details>

**References**

- Official: [Disabling or limiting GitHub Actions for your organization](https://docs.github.com/en/organizations/managing-organization-settings/disabling-or-limiting-github-actions-for-your-organization) — Reading goal: set allowed actions, SHA pinning and default token permissions.
- Official: [About Actions policies](https://docs.github.com/en/actions/concepts/about-actions-policies) — Reading goal: use actor and event rules for workflow execution protections.
- Official: [Creating workflow templates](https://docs.github.com/en/actions/how-tos/reuse-automations/create-workflow-templates) — Reading goal: publish templates from the organization's `.github` repository.
- Official: [REST API endpoints for organization rules](https://docs.github.com/en/rest/orgs/rules) — Reading goal: target rulesets by repository property and require status checks.
- Official: [Available rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) — Reading goal: compare required status checks with required code scanning results.
- Official: [Enforce workflow lockfiles](https://docs.github.com/en/actions/how-tos/administer/enforce-workflow-lockfiles) — Reading goal: pilot and enforce the Require lockfile policy.
- Study: [OpenID Connect reference](https://docs.github.com/en/actions/reference/security/oidc) — Reading goal: use subject templates and `repo_property_*` claims.

**Related:** [L-010 GitHub organizations and rulesets at scale](L-010-github-organizations-and-rulesets-at-scale.md) · [S-015 supply-chain policy for actions](../03-senior/S-015-actions-supply-chain-pinning-and-attestations.md) · [S-016 central reusable deploy workflow](../03-senior/S-016-central-reusable-deploy-workflow-with-oidc.md)
