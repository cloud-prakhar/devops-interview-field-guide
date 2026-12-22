# L-015 · A third-party action was compromised: lead the organization-wide response

> “A security feed reports that a popular third-party action had all its version tags repointed 14 hours ago to code that prints runner secrets into the job log. We have 300 repositories, several public. Some reference that action by tag. You're the incident lead. What happens in the next two hours, and the next two weeks?”

**ID:** L-015 · **Band:** Lead · **Technology:** GitHub Actions · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Security, Reliability · **Also:** Git and GitHub · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You **stop new exposure first**: block the action across the organization through the allowed-actions policy, and pin or replace it.
- You **scope by evidence**:
  - which repositories reference the action;
  - which workflow runs used it inside the compromise window;
  - which secrets and tokens those jobs could see.
- You treat every secret available to an affected job as **exposed**. You rotate them, and **delete the logs** where they were printed. Public repository logs are visible to any signed-in GitHub user.
- You coordinate 300 repositories with a small central team: a tracking sheet, owners, a deadline, and automation for the repetitive parts.
- You fix the class of problem, not the one action: pinning or lockfiles, an allow-list, OIDC instead of stored secrets, least-privilege tokens.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd open an incident with an incident lead, a technical lead, a communications owner, and a tracking sheet with one row per affected repository.

**First 30 minutes: stop the bleeding.** Add the action to the organization's blocked patterns in the allowed-actions policy, so every new run that uses it fails instead of leaking. Tell engineers not to re-run failed jobs blindly. Publish a short internal notice: what happened, what's blocked, who to contact.

**Next hour: scope.**
- Code search and the API find every workflow that references the action, and whether by tag or by SHA. A SHA pinned before the compromise is safe.
- For each affected workflow, list runs created inside the compromise window.
- For each run, record which secrets and environments the job could see, and the `GITHUB_TOKEN` permissions.
- Download and search those logs for leaked values, then delete them. In public repositories, any signed-in GitHub user could have read them, so I'd assume they were read.

**Then rotate.** Every secret reachable by an affected job is rotated, starting with production cloud credentials, registry tokens and deploy keys. Then check those systems' own logs for use of the old credentials between the compromise and the rotation. A job's `GITHUB_TOKEN` expires when the job ends, but anything it could write in that time needs checking.

**Two weeks out:** close the class of problem.
- Pin all third-party actions to SHAs, or adopt lockfiles if we have Enterprise Cloud.
- Enforce the SHA policy and keep a reviewed allow-list.
- Replace stored cloud keys with OIDC, so a leaked log contains nothing long-lived.
- Default tokens to read-only.

Then a blameless review: how long detection took, and which repositories were slow to rotate.”

</details>

## How it works and why

**Why tags were the exposure.** A tag reference is resolved when the job starts. Repointing the tags changed what ran in every workflow using `@v1`, `@v2` and so on, until someone noticed. A full-length SHA pinned before the compromise kept running the old code ([S-015](../03-senior/S-015-actions-supply-chain-pinning-and-attestations.md)).

**Blocking quickly.** The organization's allowed-actions setting accepts patterns, with `!` to block: `!evil-org/popular-action@*` stops every reference to it. It works only when the organization uses “allow select actions”, so organizations that allow all actions should switch to a list as part of this incident.

**What a leaking job exposes.**
- **Secrets** the job referenced or inherited: repository, organization and environment secrets. Runner-side masking hides only exact values; code that encodes or splits them defeats it.
- **The `GITHUB_TOKEN`** with the job's permissions. It's valid for the job's duration, but anything it wrote during the job (commits, tags, releases, packages) must be reviewed.
- **Cloud credentials** from OIDC are short-lived; stored access keys are not.
- **Self-hosted runner** state, if any affected jobs ran on persistent runners ([S-013](../03-senior/S-013-self-hosted-runner-isolation-design.md)).

**Logs.** You must be signed in to GitHub to view workflow run information, including for public repositories. So in public repositories, any signed-in user could have read the leaked values during the window. GitHub's secure-use guide says that if a secret reaches a log unredacted, delete the log and rotate the secret. Logs can be deleted per run in the UI or with the REST API (“Delete workflow run logs”).

**Scoping runs.** The REST API lists workflow runs per repository and can filter by `created` date, `event`, `head_sha` and more (up to 1,000 results per search with those filters). Combined with the list of affected workflows, that gives the runs inside the window.

**Coordinating 300 repositories.** A central team can't edit every repository by hand. Automate:
- the inventory and the run list;
- pull requests that replace the reference with a safe SHA or an alternative;
- a dashboard of rotation status.

Each repository's owner confirms rotation for their own secrets.

The diagram shows the order of work. Red is containment, blue is scoping, green is recovery.

```mermaid
flowchart LR
  A["Alert: tags repointed<br/>14 h ago"] -->|"minute 0-30"| B["Block action org-wide:<br/>!owner/action@*"]
  B -->|"scope"| C["Repos referencing it<br/>(tag vs pre-compromise SHA)"]
  C -->|"runs in window"| D["Runs + secrets visible<br/>to each job"]
  D -->|"search, then delete logs"| E["Leaked values confirmed"]
  D -->|"assume exposed"| F["Rotate secrets,<br/>check their use"]
  F -->|"2 weeks"| G["SHA pins or lockfiles,<br/>OIDC, read-only tokens"]
  classDef red fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef blue fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef green fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,B red
  class C,D,E blue
  class F,G green
```

## Worked example

Scoping with the GitHub CLI (organization, action and dates are placeholders; output illustrative):

```text
# 1. Which repositories reference the action, and how?
$ gh search code --owner <your-org> "uses: evil-org/popular-action" --json repository,path \
    -q '.[] | "\(.repository.nameWithOwner) \(.path)"' > refs.txt
$ wc -l refs.txt
47 refs.txt

# 2. Runs of those workflows created in the compromise window
$ gh api -X GET "repos/<your-org>/payments/actions/runs" \
    -f created='2026-12-21T19:00:00Z..2026-12-22T09:30:00Z' \
    -q '.workflow_runs[] | [.id, .name, .event, .created_at] | @tsv'
91234567890   ci    pull_request   2026-12-21T20:14:03Z
91234567911   ci    push           2026-12-22T07:02:44Z

# 3. Delete the logs of an affected run (after copying evidence to a secure place)
$ gh api -X DELETE repos/<your-org>/payments/actions/runs/91234567890/logs
```

Code search only finds references in the default branch's indexed files. Also check other branches with recent runs, and reusable workflows or composite actions that call the action indirectly.

The tracking sheet, one row per repository (illustrative):

| Repository | Visibility | Ref | Runs in window | Secrets in scope | Logs deleted | Rotated | Owner |
| --- | --- | --- | --- | --- | --- | --- | --- |
| payments | private | `@v3` | 2 | NPM_TOKEN, AWS keys (prod) | yes | in progress | team-pay |
| docs-site | public | `@v3` | 5 | DEPLOY_KEY | yes | done | team-web |
| infra-tools | private | SHA (pinned in March) | 0 | none | n/a | n/a | platform |

Rotation order: production cloud credentials and package registry tokens first, then deploy keys and third-party API tokens.

## What changes if…

**Follow-up:** “Two days later, a team says they can't rotate a partner API key for a month because the partner's process is slow. What do you do?”

<details>
<summary>Answer</summary>

Treat that key as known-compromised and reduce its blast radius until rotation:
- ask the partner to restrict it by source IP or scope, or to monitor its use;
- review the partner-side logs for use since the compromise;
- remove it from any workflow that doesn't strictly need it;
- add detection for unusual use on our side.

Escalate through the partner relationship with the incident as justification; most partners expedite rotation for a confirmed leak. Record it as an open risk with an owner and an end date, signed off by the right person.

**Common mistake:** declaring the incident closed once the action is blocked. Blocking stops new leaks; the secrets already printed stay valid until rotated, and in public repositories they may already have been copied.

</details>

## Practice and references

**Exercise:** For your organization or a test one, list how many workflows reference third-party actions by tag rather than full SHA, and how many repositories store long-lived cloud credentials as secrets. Estimate how long a full rotation would take today if one popular action were compromised.

<details>
<summary>Answer key</summary>

A quick inventory:
- `gh search code --owner <org> "uses:"`, or each repository's `.github/workflows`. Any `@` reference that isn't 40 hex characters is a tag or branch.
- Repository and organization secret names through the API (values are never readable).
- Count secrets that look like long-lived credentials, such as cloud access keys and registry tokens.

The estimate is usually days to weeks, dominated by secrets owned by many teams and external partners. The lesson is to reduce what there is to rotate:
- OIDC for cloud access;
- fewer stored secrets;
- SHA pins or lockfiles so tag repointing can't reach you.

Reading inventory data is free.

</details>

**References**

- Official: [Secure use reference](https://docs.github.com/en/actions/reference/security/secure-use) — Reading goal: pin actions, and delete logs and rotate secrets after a leak.
- Official: [Disabling or limiting GitHub Actions for your organization](https://docs.github.com/en/organizations/managing-organization-settings/disabling-or-limiting-github-actions-for-your-organization) — Reading goal: block an action with a `!` pattern.
- Official: [Using workflow run logs](https://docs.github.com/en/actions/how-tos/monitor-workflows/use-workflow-run-logs) — Reading goal: know who can view logs and how to delete them.
- Official: [REST API endpoints for workflow runs](https://docs.github.com/en/rest/actions/workflow-runs) — Reading goal: list runs by date and delete run logs.
- Official: [Workflow dependency lockfiles](https://docs.github.com/en/actions/concepts/security/workflow-dependency-lockfiles) — Reading goal: lock transitive action dependencies.
- Study: [GitHub Security Lab: untrusted input](https://securitylab.github.com/resources/github-actions-untrusted-input/) — Reading goal: understand other ways workflows leak secrets.

**Related:** [S-015 supply-chain policy for actions](../03-senior/S-015-actions-supply-chain-pinning-and-attestations.md) · [L-011 compromised maintainer account](L-011-compromised-maintainer-account.md) · [L-013 GitHub Actions governance](L-013-github-actions-governance-for-300-repositories.md)
