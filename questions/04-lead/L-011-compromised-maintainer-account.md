# L-011 · Lead the response to a compromised maintainer account

> “At 02:10 a maintainer's GitHub account pushed a commit to `release/4.x` of our widely used open-source library and created tag `v4.2.1`. Our release workflow built and published it to the package registry. The maintainer was asleep; their laptop was compromised. You're the incident lead. Walk me through the first hour and the following week.”

**ID:** L-011 · **Band:** Lead · **Technology:** Git and GitHub · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Security, Reliability · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You **organise** the response:
  - an incident lead;
  - a technical lead for GitHub and the registry;
  - a communications owner;
  - a timeline kept from minute one.
- You **contain** in the right order:
  1. stop further damage (account access, publishing);
  2. protect users (pull or deprecate the bad version, warn them);
  3. preserve evidence before cleaning up.
- You **scope** with system evidence:
  - the organization audit log, including Git events where available;
  - the repository activity view for pushes and force pushes;
  - workflow runs, releases, and changes to rules, keys, webhooks and apps.
- You know **which credentials outlive a password reset**:
  - personal access tokens;
  - SSH keys;
  - OAuth and GitHub App authorizations;
  - SSO-authorized credentials;
  - secrets the account could reach through workflows.
- You turn it into **lasting controls**:
  - no single account can release alone;
  - protected tags;
  - immutable releases;
  - phishing-resistant two-factor authentication;
  - token policies.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First five minutes: declare an incident, name roles, open a timeline. I'm incident lead; one engineer owns GitHub and registry actions, one person owns communication.

Containment, in parallel:
- Cut the account off from the organization. Remove it from the org or the maintainers team. If we use SAML single sign-on, revoke its sessions and authorized credentials, and revoke its fine-grained tokens at org level. Revoking a token doesn't kill SSH keys created by it, so the account's SSH keys must go too.
- Disable the release workflow and protect the release branch and tags so nothing else publishes.
- Deal with the published package: deprecate or yank `4.2.1` in the registry and publish a security advisory, so users and scanners are warned. Before deleting anything, I'd export the audit log and save the commit, tag and workflow logs as evidence.

Scoping: what did this account do, and what could it reach? I'd pull audit log events for the actor since its last known-good activity. Git push events are available through the audit log API on Enterprise Cloud, but only for seven days, so we export them first. The activity view shows pushes and force pushes per branch. I'd also look for new deploy keys, webhooks, apps, ruleset changes, rule bypasses (`protected_branch.policy_override`) and workflow edits. Every secret available to workflows the account could edit or trigger counts as exposed, so it gets rotated.

Recovery: revert the malicious commit, release `4.2.2` from a clean, reviewed commit, and update the advisory with the fixed version and indicators of compromise.

The next week is about why one account could release alone. Releases should need a second person: a ruleset on release branches and tags, a protected `release` environment with a required reviewer, immutable releases, and publishing with short-lived OIDC credentials rather than a stored token. Maintainers should use passkeys or security keys. Then a blameless review with a dated action list.”

</details>

## How it works and why

**Roles and timeline.** Security incidents fail when everyone acts at once and evidence disappears. One incident lead decides and sequences, a technical owner executes, and a communications owner handles users, the registry and leadership. A shared timeline records every action with its time; it becomes the advisory and the review.

**Credentials that survive a password reset.**

| Credential | How to cut it |
| --- | --- |
| Web sessions | Password and 2FA reset by the owner; with SAML SSO, an org owner can revoke the member's active SAML sessions |
| Personal access tokens | With SSO, revoke authorized credentials; org owners can also revoke fine-grained token access, or restrict tokens by org policy. A revoked token can still read public resources, and SSH keys it created keep working |
| SSH keys and deploy keys | Remove from the account and from repositories |
| OAuth apps and GitHub App authorizations | Review and revoke for the account and the org |
| Workflow secrets | Treat every secret the account could reach through workflows it could edit or trigger as exposed; rotate |

**Scoping evidence.**
- **Organization audit log.** Org owners see actions by actor and time. On GitHub Enterprise Cloud, the REST endpoint `GET /orgs/{org}/audit-log` returns events, filtered with `phrase`, with `include=git` adding Git events such as `git.push` and `git.clone`. Git events are API-only there, with seven-day retention, so export them immediately. Other useful events: `protected_branch.policy_override`, `repository_ruleset.update`, `org.remove_member`, `personal_access_token.access_revoked`.
- **Repository activity view.** Shows pushes, merges, force pushes and branch changes, with the authenticated user, filterable by branch, user and type.
- **Actions run history.** Which workflows ran, from which commits, with which environments, and which jobs published.

**Users first.** A malicious version in a public registry spreads with every install. Use the registry's own mechanism to stop new installs (for example, deprecate or yank), and publish a **repository security advisory**. Repository advisories can request a CVE identifier. For ecosystems the dependency graph supports, GitHub publishes them to the GitHub Advisory Database, which is what Dependabot alerts and many scanners read. State the affected and fixed versions and what users should check on machines that installed it.

**Lasting controls.**
- **No single-person release.** Rulesets on release branches and tags requiring pull requests with approval of the most recent push by someone else, and a protected `release` environment with a required reviewer and prevent self-review (see [L-009](L-009-release-governance-separation-of-duties.md)).
- **Immutable releases.** Once published, the release's tag can't be moved or deleted while the release exists, and assets can't be changed.
- **No stored publish token.** Publish with short-lived OIDC credentials where the registry supports trusted publishing, so there's nothing on a laptop or in a secret to steal.
- **Phishing-resistant sign-in.** Passkeys or security keys for maintainers.
- **Token policy.** Maximum token lifetime, approval for fine-grained tokens, and restricted classic tokens.

The diagram shows the order of the first hour. Red is containment, blue is evidence, green is recovery.

```mermaid
flowchart LR
  D["02:40 alert:<br/>unexpected v4.2.1"] -->|"declare, assign roles"| C1["Cut account access:<br/>org removal, SSO sessions,<br/>tokens, SSH keys"]
  C1 -->|"stop publishing"| C2["Disable release workflow,<br/>lock release refs"]
  C2 -->|"protect users"| C3["Deprecate or yank 4.2.1,<br/>draft advisory"]
  C1 -->|"export now<br/>(7-day Git events)"| E["Evidence: audit log,<br/>activity view, run logs"]
  E -->|"scope"| R["Rotate exposed secrets,<br/>revert, release 4.2.2"]
  C3 -->|"publish fixed version"| R
  classDef contain fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ev fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef rec fill:#dcfce7,stroke:#15803d,color:#14532d
  class D,C1,C2,C3 contain
  class E ev
  class R rec
```

## Worked example

Evidence commands (the organization, user and dates are placeholders; the audit log API is for GitHub Enterprise Cloud organizations):

```text
$ gh api -X GET /orgs/<your-org>/audit-log \
    -f phrase='actor:<maintainer> created:>=2026-12-20' -f include=all --paginate \
    > evidence/audit-<maintainer>.json
$ jq -r '.[] | [.created_at, .action, .repo // "-"] | @tsv' evidence/audit-<maintainer>.json | sort | head
```

`created_at` in these events is in milliseconds since the epoch. Convert it before building the timeline.

An illustrative timeline built from that evidence:

```text
01:52  public_key.create   (new SSH key added to the account)
02:10  git.push        <org>/lib  refs/heads/release/4.x
02:10  git.push        <org>/lib  refs/tags/v4.2.1
02:11  workflow run    release.yml on v4.2.1  -> published 4.2.1
02:40  community report: 4.2.1 posts environment variables to an external host
02:46  org.remove_member <maintainer>          (incident lead)
02:49  release workflow disabled
02:58  4.2.1 deprecated in the registry; advisory draft opened
04:30  4.2.2 published from reviewed commit; advisory published
```

Questions the timeline answers: when access started (01:52, earlier than the push), what ran with secrets (the release job), and what users need to do (anyone who installed 4.2.1 between 02:11 and 02:58).

## What changes if…

**Follow-up:** “Leadership asks: ‘How do we make sure this can never happen again?’ What do you commit to, and what don't you promise?”

<details>
<summary>Answer</summary>

Commit to specific controls with owners and dates:
- two-person release (ruleset plus protected environment);
- immutable releases;
- OIDC-based publishing with no stored publish token;
- phishing-resistant 2FA required for maintainers;
- token lifetime and approval policies;
- audit log streaming so Git events aren't limited to seven days of API access.

Also commit to a quarterly drill of this exact runbook.

Don't promise “never”. A determined attacker with a maintainer's unlocked laptop can still do harm. The honest promise is that one compromised account can no longer publish alone, and that you'd detect and contain it within a stated time.

**Common mistake:** resetting the maintainer's password and calling it contained. Tokens, SSH keys and app authorizations keep working after a password change, and the attacker may have added their own deploy key or webhook. Cut every credential type and look for persistence.

</details>

## Practice and references

**Exercise:** For one organization you can administer (or a test organization), list every way a single maintainer could get code into a published release today. For each path, name the control that would require a second person.

<details>
<summary>Answer key</summary>

Typical paths:
- push directly to a release branch (fix with a ruleset that requires pull requests and approval of the most recent push);
- create or move a tag (tag ruleset, immutable releases);
- edit the release workflow on a branch and run it (require the protected `release` environment, whose deployment branch policy allows only protected refs);
- use a stored registry token from their machine (replace with OIDC trusted publishing and revoke personal tokens);
- approve their own deployment (prevent self-review on the environment);
- bypass rules as an admin (keep bypass lists empty except a break-glass team with alerting).

Reviewing settings is free; making changes on a real organization should go through its normal change process.

</details>

**References**

- Official: [Viewing and managing a member's SAML access](https://docs.github.com/en/enterprise-cloud@latest/organizations/granting-access-to-your-organization-with-saml-single-sign-on/viewing-and-managing-a-members-saml-access-to-your-organization) — Reading goal: revoke sessions and authorized credentials.
- Official: [Reviewing and revoking personal access tokens](https://docs.github.com/en/organizations/managing-programmatic-access-to-your-organization/reviewing-and-revoking-personal-access-tokens-in-your-organization) — Reading goal: revoke token access and know what still works.
- Official: [Audit log events for your organization](https://docs.github.com/en/organizations/keeping-your-organization-secure/managing-security-settings-for-your-organization/audit-log-events-for-your-organization) — Reading goal: find Git, ruleset and bypass events, and their retention.
- Official: [Using the activity view](https://docs.github.com/en/repositories/viewing-activity-and-data-for-your-repository/using-the-activity-view-to-see-changes-to-a-repository) — Reading goal: see pushes and force pushes per branch and user.
- Official: [Immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) — Reading goal: lock release tags and assets.
- Official: [Repository security advisories](https://docs.github.com/en/code-security/concepts/vulnerability-reporting-and-management/repository-security-advisories) — Reading goal: publish an advisory and request a CVE.
- Study: [Setting a personal access token policy](https://docs.github.com/en/organizations/managing-programmatic-access-to-your-organization/setting-a-personal-access-token-policy-for-your-organization) — Reading goal: restrict classic tokens and cap token lifetime.

**Related:** [L-009 release governance and separation of duties](L-009-release-governance-separation-of-duties.md) · [S-011 signed commits and tags](../03-senior/S-011-signed-commits-and-tags.md) · [S-015 supply-chain policy for actions](../03-senior/S-015-actions-supply-chain-pinning-and-attestations.md)
