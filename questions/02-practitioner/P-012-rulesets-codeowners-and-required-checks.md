# P-012 · Protect `main` with a ruleset, CODEOWNERS and required checks

> “Set up a repository so nothing reaches `main` without a passing CI build and a review, and changes to the Terraform and workflow folders also need the platform team's approval. Show me the files and settings.”

**ID:** P-012 · **Band:** Practitioner · **Technology:** Git and GitHub · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Reliability · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You write a correct **`CODEOWNERS`** file: location, pattern order (the **last matching pattern wins**), and owners with **write access**.
- You make **`CODEOWNERS` itself** owned by a trusted team, so nobody can remove themselves as owner.
- You create a **branch ruleset** targeting the default branch with:
  - require a pull request, approvals, code owner review, and dismissal of stale approvals;
  - required status checks;
  - block force pushes and deletion.
- You know the **required check name** must match what CI reports, and that a check that never runs leaves the PR blocked.
- You keep **bypass** narrow and test the setup with a real pull request.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Two pieces: a `CODEOWNERS` file and a ruleset.

The `CODEOWNERS` file goes in `.github/`. Patterns work like `.gitignore`, mostly, and order matters because the last matching pattern wins. So I'd put a default owner first, then `/infra/terraform/` and `/.github/workflows/` owned by `@<your-org>/platform`, and finally `/.github/CODEOWNERS` owned by the platform team, so the ownership rules can't be quietly changed. Owners must have write access, and teams must be visible.

Then a branch ruleset on the default branch, set to Active:
- require a pull request with one approval and code owner review;
- dismiss stale approvals when new commits are pushed;
- require approval of the most recent push by someone other than the pusher;
- require the `build` and `test` status checks;
- block force pushes and deletions.

I'd keep the bypass list empty or limited to a break-glass team.

Two details people miss. The required check name has to match exactly what CI reports, which for Actions is the job's name. And if a workflow doesn't run for some PRs, for example because of path filters, that required check stays pending forever. Finally, I'd test it: open a PR that changes a Terraform file, confirm the platform team is requested, and confirm the merge button stays blocked until checks pass and they approve.”

</details>

## How it works and why

**CODEOWNERS.**
- **Location.** GitHub looks in `.github/`, the repository root, then `docs/`, and uses the first file it finds.
- **Which version applies.** The file on the pull request's **base branch** is used. A PR can't change its own reviewers by editing `CODEOWNERS`.
- **Patterns.** Most `.gitignore` rules apply, but `!` negation and `[ ]` ranges don't. GitHub's own example comment says the last matching pattern takes the most precedence.
- **Invalid lines are skipped**, and GitHub highlights the errors when you view the file.
- **Size.** Files over 3 MB aren't loaded.
- **Owners** must have explicit write access; a team must be visible and have write access.
- **Self-protection.** GitHub's docs recommend `.github/CODEOWNERS` with an owner for the file itself or the whole `.github/` directory, so the rules can't be edited without that owner's review.

Code owners are **requested** automatically. Their approval is **required** only when the ruleset turns on “Require review from Code Owners”.

**Rulesets.** A ruleset is a named set of rules with a target (branches or tags), an **enforcement status** (Active, Disabled, or Evaluate on Enterprise plans) and an optional **bypass list**. Rules from several rulesets add up, and the strictest result applies.

The rules used here:

| Rule | Effect |
| --- | --- |
| Require a pull request before merging | No direct pushes |
| Required approvals: 1 | At least one approving review from someone with write access |
| Require review from Code Owners | Matching code owners must approve |
| Dismiss stale approvals on push | New commits need fresh approval |
| Require approval of the most recent reviewable push | The last pusher can't approve their own push |
| Require status checks to pass | Named checks must succeed on the latest commit |
| Block force pushes; restrict deletions | History can't be rewritten or the branch deleted |

**Required check names.**
- The required check is matched **by name**. For GitHub Actions the check shows the job's display name (`jobs.<job_id>.name`, or the job ID if unset).
- GitHub's troubleshooting page notes that a check has to have completed in the repository in the past seven days before you can pick it in the settings.
- A required check that never reports, for example a workflow skipped by path filters, leaves the PR **pending**.
- With a merge queue, workflows also need the `merge_group` trigger.

The diagram shows what a PR that touches Terraform files must satisfy. Blue are inputs, purple the ruleset's checks, green the result.

```mermaid
flowchart LR
  PR["PR changes infra/terraform/main.tf"] -->|"base branch CODEOWNERS"| CO["Request @your-org/platform"]
  PR -->|"workflow runs"| CK["Checks: build, test"]
  CO -->|"approval"| RS{"Ruleset on main"}
  CK -->|"success on latest commit"| RS
  RS -->|"all rules pass"| M["Merge allowed"]
  RS -.->|"new push: approvals dismissed"| CO
  classDef in fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef rule fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class PR,CO,CK in
  class RS rule
  class M ok
```

## Worked example

`.github/CODEOWNERS` (team names are placeholders):

```text
# Default owners for everything not matched below.
*                       @<your-org>/app-team

# Infrastructure and CI need the platform team. Later lines win.
/infra/terraform/       @<your-org>/platform
/.github/workflows/     @<your-org>/platform

# Protect the ownership rules themselves.
/.github/CODEOWNERS     @<your-org>/platform
```

The CI workflow, whose job names become the check names `build` and `test`:

```yaml
name: ci
on:
  pull_request:
  merge_group:
permissions:
  contents: read
jobs:
  build:
    name: build
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: make build
  test:
    name: test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: make test
```

The ruleset as JSON, created with the GitHub CLI and the REST API. The field names are from the repository rules API reference; this was validated as JSON but not sent to a real repository.

```json
{
  "name": "protect-main",
  "target": "branch",
  "enforcement": "active",
  "conditions": { "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] } },
  "bypass_actors": [],
  "rules": [
    { "type": "deletion" },
    { "type": "non_fast_forward" },
    { "type": "pull_request", "parameters": {
        "required_approving_review_count": 1,
        "require_code_owner_review": true,
        "dismiss_stale_reviews_on_push": true,
        "require_last_push_approval": true,
        "required_review_thread_resolution": true } },
    { "type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": false,
        "required_status_checks": [ { "context": "build" }, { "context": "test" } ] } }
  ]
}
```

```bash
gh api --method POST repos/<your-org>/<repo>/rulesets --input protect-main.json
gh api repos/<your-org>/<repo>/rules/branches/main     # rules that now apply to main
```

## What changes if…

**Follow-up:** “Developers complain that PRs changing only `docs/` are blocked forever on the `test` check. What happened, and how do you fix it without weakening protection?”

<details>
<summary>Answer</summary>

The `ci` workflow probably has a `paths` or `paths-ignore` filter, so it doesn't run for docs-only changes, and the required `test` check never reports, so it stays pending. Fixes that keep protection:
- remove the path filter so the workflow always runs, and skip expensive steps inside the job when only docs changed (a job skipped by an `if:` condition reports success);
- or add a small job with the same check name that runs for docs-only PRs.

Don't drop `test` from the required list or add a wide bypass.

**Common mistake:** naming a required check after the workflow file or a job ID while the job has a different display name. The ruleset waits for a check name that never appears, and the PR looks stuck for no visible reason.

</details>

## Practice and references

**Exercise:** In a test repository you own, add the `CODEOWNERS` file and the workflow above, and create the ruleset in the web UI (Settings → Rules → Rulesets). Open three PRs: one changing `README.md`, one changing `infra/terraform/main.tf`, and one changing `.github/CODEOWNERS`. Record who was requested and what blocked each merge. Delete the test repository when you're done.

<details>
<summary>Answer key</summary>

The `README.md` PR requests `app-team` (default owner) and needs one approval plus passing `build` and `test`. The Terraform PR requests `platform`, because the later pattern wins, and needs their approval. The `CODEOWNERS` PR requests `platform` as well, so nobody can quietly change the ownership rules. In each case a new push after approval dismisses the approval. On a personal account, use your own username and a second account instead of teams. Code owner review on private repositories needs a paid plan, so a public test repository is the simplest choice. Deleting the repository removes everything; nothing costs money.

</details>

**References**

- Official: [About code owners](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners) — Reading goal: learn the file locations, pattern rules, base-branch behaviour and how to protect the file itself.
- Official: [Available rules for rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) — Reading goal: understand each pull request and status check rule.
- Official: [REST API endpoints for rules](https://docs.github.com/en/rest/repos/rules) — Reading goal: map the UI settings to `pull_request` and `required_status_checks` parameters.
- Official: [Troubleshooting required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks) — Reading goal: see why checks stay pending and how names must match.
- Official: [Workflow syntax: jobs.<job_id>.name](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — Reading goal: control the job name that becomes the check name.
- Study: [GitHub Skills](https://github.com/skills) — Reading goal: practise pull requests and repository settings in guided exercises.

**Related:** [P-011 trunk-based versus GitFlow](P-011-trunk-based-versus-gitflow.md) · [S-009 monorepo versus polyrepo](../03-senior/S-009-monorepo-versus-polyrepo.md) · [L-010 GitHub organizations and rulesets at scale](../04-lead/L-010-github-organizations-and-rulesets-at-scale.md)
