# L-010 · Six GitHub organizations after acquisitions: consolidate, or govern them as they are?

> “After two acquisitions we have six GitHub organizations and about 900 repositories under one enterprise account. Branch protection is configured repository by repository, inconsistently, and some production repositories have none. Leadership asks: should we merge everything into one organization? And how do we get consistent protection quickly?”

**ID:** L-010 · **Band:** Lead · **Technology:** Git and GitHub · **Style:** Decision · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Architecture · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You separate the **two decisions**: organization structure (collaboration, access, ownership) and **protection consistency** (rules). The second doesn't need to wait for the first.
- You use **enterprise and organization rulesets targeted by custom properties** rather than per-repository settings, and you roll them out in **Evaluate** mode first to see what would break.
- You decide structure with **criteria**: GitHub's own guidance to group by related work or by shared governance needs, plus the costs of moving (integrations, permissions, URLs).
- You plan the rollout and measure it: classify repositories, coverage of production repositories, bypass usage, and a deadline for legacy branch protection.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I wouldn't make consistent protection wait for a reorganisation. Those are two decisions, and the second is urgent.

For protection, I'd use rulesets at the enterprise level, which can target organizations and repositories by custom properties. Step one is to classify: every repository gets properties like `tier` (production, internal, experiment) and `owner`. Step two is a small set of enterprise rulesets: production repositories require pull requests with an independent approval, required checks and no force pushes, with push rules for sensitive files. Step three is running them in Evaluate mode for two weeks, using rule insights to see which pushes and merges would have failed, and fixing those teams' workflows before switching to Active. Then we convert or remove the old per-repository branch protection so there's one source of truth.

For structure, GitHub's guidance is to create organizations either around related work or around different governance needs, and to be deliberate, because adding organizations is easier than removing them. So I'd ask: do the acquired companies have different compliance or access needs? If one handles regulated data, it stays separate. If the others are just historical, I'd merge them into the main organization over a few quarters, team by team. Transfers keep history and redirect old URLs, but integrations, secrets, apps and team permissions have to be redone.

I'd report coverage: the percentage of production repositories under active rulesets, which should reach 100% in about six weeks, while the organization merge takes longer and is tracked separately.”

</details>

## How it works and why

**Rulesets at scale.**
- A ruleset is a named list of rules for branches, tags or pushes. When several rulesets target the same branch, their rules are **aggregated and the most restrictive version applies**.
- Rulesets also layer with any classic branch protection on the same branch.
- Enterprise owners can create rulesets that target **organizations** (all, a list, an `fnmatch` name pattern, or organization custom properties), then repositories and branches within them.
- Organization owners can target repositories by **custom properties**. A property can be required for every repository, with a default value, so new repositories are classified from the start.

**Evaluate before Active.** Rulesets have enforcement statuses: **Active**, **Disabled** and, on GitHub Enterprise, **Evaluate**. In Evaluate mode, rule insights show which actions would have passed or failed if the ruleset had been active. The same data is available from the rule suites REST API. That turns the rollout from a big-bang risk into a measured migration.

**Bypass.** Each ruleset can allow certain roles, teams or GitHub Apps to bypass it. For push rulesets, bypass permissions are inherited by the repository's whole fork network. Keep bypass lists short and monitored.

**Structure.** GitHub's enterprise best practices describe two models: organizations that **group related work**, and organizations that **group similar governance requirements** (for example confidential projects with restricted access). It advises being intentional, because it's easier to add organizations than to remove them. It also names the trade-offs of many organizations: @-mentions only work within an organization, and resources are harder to find. Moving repositories uses **repository transfer**. Links to the old location are redirected, and Git operations on the old URL continue to work. GitHub Pages sites aren't redirected.

The diagram shows the two tracks running in parallel. Blue is protection (fast), purple is structure (slow), green is the end state.

```mermaid
flowchart LR
  subgraph Fast["Track 1: protection, weeks"]
    C["Classify repositories<br/>custom property tier and owner"] -->|"Target by property"| E["Enterprise rulesets<br/>in Evaluate mode"]
    E -->|"Rule insights: would-fail list"| FIX["Fix team workflows"]
    FIX -->|"Switch to Active"| A["Production repos protected"]
    A -->|"Retire per-repo protection"| ONE["One source of truth"]
  end
  subgraph Slow["Track 2: structure, quarters"]
    D["Decide by criteria<br/>related work or governance needs"] -->|"Regulated unit stays separate"| KEEP["Keep org B"]
    D -->|"Historical orgs"| MERGE["Transfer repos team by team"]
  end
  ONE -->|"Rules follow repos by property"| END["Consistent protection<br/>whatever the org"]
  MERGE -->|"Same properties, same rules"| END
  classDef fast fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef slow fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef done fill:#dcfce7,stroke:#15803d,color:#14532d
  class C,E,FIX,A,ONE fast
  class D,KEEP,MERGE slow
  class END done
```

## Worked example

**Classification first** (read-only inventory with the GitHub CLI; repeat per organization, then set properties through the organization settings or the REST API):

```bash
gh repo list <your-org> --limit 1000 --json name,isArchived,pushedAt,visibility \
  --jq '.[] | select(.isArchived|not) | [.name, .visibility, .pushedAt] | @tsv' > repos.tsv
```

**Ruleset design** (kept small on purpose):

| Ruleset | Target | Rules | Enforcement path |
| --- | --- | --- | --- |
| `prod-default-branch` | Organizations: all; repositories: `tier=production`; branch: default | PR required, 1 approval, approval of most recent push, code owners, required checks `ci/test` and `security/scan`, block force push and deletion | Evaluate 2 weeks → Active |
| `release-tags` | `tier=production`; tags `v*` | Restrict creation and deletion to release app; block updates | Evaluate 1 week → Active |
| `no-secrets-files` (push) | Private and internal repos | Restrict file paths `**/.env`, `**/*.pem` | Evaluate 2 weeks → Active |
| `baseline` | All repositories; default branch | Block force push and deletion | Active immediately |

**Evaluate-mode results after two weeks** (illustrative):

| Finding | Count | Action |
| --- | --- | --- |
| Merges that would have failed: no approval | 214 in 31 repos | Teams adopt PR flow; 6 repos had bots merging directly → move bot to bypass list with justification |
| Pushes of `.env` files | 3 | Secrets rotated (S-010), files removed |
| Release tags created by humans | 12 | Move tagging into the release workflow |

**Decision record for structure:**

| Org | Contents | Decision | Reason |
| --- | --- | --- | --- |
| main | Core products | Keep | Primary |
| acq-health | Regulated health data | **Keep separate** | Different access and audit needs |
| acq-legacy, tools, sandbox, archive | Historical | Merge into main over 2 quarters; archive the rest | No distinct governance need; collaboration cost |

## What changes if…

**Follow-up:** “A senior engineer argues rulesets in Evaluate mode are pointless and we should just switch everything to Active this week. How do you respond?”

<details>
<summary>Worked answer</summary>

Agree on the goal, disagree on the method. Switching 900 repositories to Active at once will break workflows nobody has mapped, such as bots that merge directly, release scripts that push tags, or teams without a second reviewer. That generates a wave of bypass requests, and bypass lists then grow until the control is weak. Evaluate mode gives a list of exactly what would fail, so we can fix the top patterns first. Offer a compromise: the `baseline` ruleset, blocking force pushes and deletion, goes Active today because it rarely breaks anything legitimate, and the stricter rulesets switch to Active after a fixed two-week evaluation window, with a published date. That's still fast, and it's measured.

**Common mistake:** recreating per-repository rules at organization level one by one. Classification by custom properties is what makes the rules follow repositories automatically when they move or are created.

</details>

## Practice and references

**Exercise:** For a test organization (or on paper), define three custom properties and two rulesets that would protect production repositories and release tags. Write down which actions you expect Evaluate mode to flag in a typical team, and how you'd fix each without adding bypasses.

<details>
<summary>Answer key</summary>

Good properties: `tier` (production, internal, experiment; required with default `internal`), `owner` (team slug), `data-class` (public, internal, confidential). Rulesets: one for the default branch of `tier=production` (PR, approval by someone other than the last pusher, required checks, no force push), one for `v*` tags (creation only by the release app). Expected flags: direct pushes by automation (fix: open PRs or use a GitHub App with an explicit, documented bypass), self-merged PRs (fix: reviewer rota), human-created tags (fix: tag in the release workflow). Each fix removes the need for a bypass rather than adding one.

</details>

**References**

- Official: [About rulesets (GitHub Enterprise Cloud)](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets) — Reading goal: understand layering, bypass and the Active, Evaluate and Disabled statuses.
- Official: [Enforcing code governance in your enterprise with rulesets](https://docs.github.com/en/enterprise-cloud@latest/admin/enforcing-policies/enforcing-policies-for-your-enterprise/enforcing-policies-for-code-governance) — Reading goal: see how enterprise rulesets target organizations and repositories.
- Official: [Managing custom properties for repositories in your organization](https://docs.github.com/en/organizations/managing-organization-settings/managing-custom-properties-for-repositories-in-your-organization) — Reading goal: make a property required with a default value.
- Official: [Managing rulesets for a repository — insights](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/managing-rulesets-for-a-repository) — Reading goal: read rule insights, including Evaluate-mode results.
- Official: [Transferring a repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository) — Reading goal: know what is and isn't redirected after a transfer.
- Study: [Best practices for organizing work in your enterprise](https://docs.github.com/en/enterprise-cloud@latest/admin/concepts/enterprise-best-practices/organize-work) — Reading goal: apply GitHub's criteria for creating or merging organizations.

**Related:** [L-009 release governance and separation of duties](L-009-release-governance-separation-of-duties.md) · [S-009 monorepo versus polyrepo](../03-senior/S-009-monorepo-versus-polyrepo.md) · [S-010 secret pushed to a public repository](../03-senior/S-010-secret-pushed-to-public-repository.md)
