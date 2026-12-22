# L-027 · Hundreds of Terraform plans suddenly show changes overnight

> “At 08:00, the nightly drift job reports changes in 210 of 400 states. Security groups everywhere want ‘updates’, and a handful of load balancer listeners want replacement. Nobody changed code. Two teams have already started applying to ‘clean up drift’. You're the incident lead. What do you do?”

**ID:** L-027 · **Band:** Lead · **Technology:** Terraform · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Reliability, Networking, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Stop the bleeding first.** Freeze Terraform applies organisation-wide, including the two teams already applying, and find out what those applies changed.
- **Find the common factor.** It's rarely 210 people changing the console overnight. Compare what changed in the tooling: provider versions in lock files, Terraform version, CI image, cloud-side changes. Use data across states, not one state examined deeply.
- **Distinguish the cases:**
  - real drift: reality changed;
  - a tooling change: the provider reads or compares differently;
  - `plan -refresh-only` and the before and after values tell them apart.
- **Recovery:**
  - pin the provider to the last good version and restore the lock files;
  - re-plan to confirm the changes disappear;
  - assess and repair anything already applied;
  - report upstream.
- **Prevention:** no unattended provider bumps straight into production, canary states for new versions, and the drift job alerting on correlated changes.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, I'd declare an incident and freeze applies everywhere: disable the apply jobs, or add a required check that fails, and message every team. The two teams already applying get a call. I want to know exactly what they applied, from their pipeline logs and the cloud audit trail.

Then, the common factor. Hundreds of states changing overnight smells like tooling, not people. I'd pull, for every state:
- the provider versions from its lock file;
- the Terraform version and CI runner image;
- whether its plan has changes, and of which resource types.

A short script over the drift job's plan JSON gives a table. If every noisy state has the new provider version, and every clean one the old, that's the answer.

To confirm, I take one noisy state, pin the previous provider version in a branch, restore the old lock entry, and plan: no changes. And `plan -refresh-only` with the new version shows whether the real objects changed. If the refresh shows nothing changed outside Terraform, but the normal plan wants updates, the provider is interpreting the same data differently.

Recovery:
- pin the provider version in the shared template and revert the bump pull requests;
- re-run the drift job and confirm the noise is gone;
- for the two teams that applied, compare before and after, and roll back any real change, such as a security group rule removed, through a normal reviewed change;
- check the provider's issue tracker and file a minimal reproduction.

Prevention:
- provider bumps go to canary states first;
- production states get the new version only after a week with clean plans;
- the drift job reports how many states changed and which provider versions they use, and pages when many states change at once.”

</details>

## How it works and why

**Why a provider change looks like drift.** A plan compares the code with the refreshed state. The provider controls both steps:
- **Read:** how the real object is turned into attributes.
- **Diff:** how attributes are compared, including normalisation such as ordering, case and defaults.

A provider release that changes either can make every state using that resource type show differences, even though neither code nor cloud changed. Some of those differences may be on create-only attributes, which makes the plan show replacements.

**Telling real drift from tooling change.**

| Check | Real drift | Provider behaviour change |
| --- | --- | --- |
| Same code, older provider version | Still shows changes | Clean |
| `plan -refresh-only` | “Objects have changed outside of Terraform” with real values | Often attribute-format changes only, or nothing |
| Cloud audit log (CloudTrail) | API calls changing the objects | No matching calls |
| Spread across states | Patchy, matches who has access | Matches exactly who got the new version |

**Lock files are the evidence.** Each state's `.terraform.lock.hcl` records the exact provider version used. If a bot bumps providers nightly and CI runs `init -upgrade`, the version can change without anyone reviewing a plan. Correlating lock-file versions with noisy plans finds the cause in minutes.

**Containing applies.** An apply on a bad plan can:
- remove security group rules that the provider misread as absent;
- replace listeners or other create-only resources, causing outages;
- write state in the new schema, which makes rollback harder ([S-027](../03-senior/S-027-terraform-provider-major-upgrade.md)).

That's why the freeze comes before diagnosis.

The diagram shows the incident path. Containment (red) comes first, then data-driven diagnosis (purple), then recovery (green).

```mermaid
flowchart TD
  A["08:00 drift job: 210/400 states changed"] -->|"declare incident"| F["Freeze all applies;<br/>call teams already applying"]
  F -->|"collect per state"| C["Lock-file versions, TF version,<br/>runner image, changed types"]
  C -->|"correlate"| Q{"Noisy states =<br/>new provider version?"}
  Q -->|"yes"| V["Confirm: old version → no changes;<br/>refresh-only shows no real drift"]
  Q -->|"no"| R["Investigate real drift:<br/>audit logs, access changes"]
  V -->|"pin version, revert bumps"| P["Re-run drift job: clean"]
  P -->|"repair"| X["Fix what was applied;<br/>report upstream"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef diag fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef n fill:#dbeafe,stroke:#2563eb,color:#172554
  class A n
  class F bad
  class C,Q,V,R diag
  class P,X ok
```

## Worked example

**Fleet triage script** (real script, run on an illustrative fleet of 12 states). The provider versions 9.1.0 and 9.2.0 are hypothetical, so no real release is implied. In practice, the drift job saves `plan.json` (from `terraform show -json`) and the lock file for each state.

```python
"""Correlate unexpected plan changes across many states with provider versions.
Reads <state>/plan.json (terraform show -json) and <state>/.terraform.lock.hcl."""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

root = Path(sys.argv[1])
by_version = defaultdict(lambda: {"states": 0, "noisy": 0, "replace": 0})
types = Counter()
for state in sorted(p for p in root.iterdir() if p.is_dir()):
    lock = (state / ".terraform.lock.hcl").read_text()
    ver = re.search(r'hashicorp/aws"\s*{\s*version\s*=\s*"([^"]+)"', lock).group(1)
    plan = json.loads((state / "plan.json").read_text())
    changes = [rc for rc in plan["resource_changes"] if rc["change"]["actions"] != ["no-op"]]
    v = by_version[ver]
    v["states"] += 1
    v["noisy"] += bool(changes)
    v["replace"] += any("delete" in rc["change"]["actions"] for rc in changes)
    types.update(rc["type"] for rc in changes)
print("aws provider | states | with changes | with replacements")
for ver, v in sorted(by_version.items()):
    print(f"{ver:>12} | {v['states']:>6} | {v['noisy']:>12} | {v['replace']:>17}")
print("changed resource types:", dict(types))
```

```text
$ python3 triage.py fleet
aws provider | states | with changes | with replacements
       9.1.0 |      4 |            0 |                 0
       9.2.0 |      8 |            8 |                 2
changed resource types: {'aws_security_group': 8, 'aws_lb_listener': 2}
```

Every state on 9.2.0 has changes, and none on 9.1.0 do. The changed types point at the provider code to read in the release notes.

**Pinning back while it's investigated** (in the shared template and each affected stack):

```hcl
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 9.1.0, != 9.2.0"   # hypothetical: exclude the bad release until fixed
    }
  }
}
```

Run `terraform init -upgrade` so the lock file moves back to 9.1.x, commit the lock file, and confirm the plan is `No changes`.

**An illustrative timeline:**

| Time | Action |
| --- | --- |
| 08:00 | Drift alert: 210 states changed |
| 08:10 | Incident declared; applies frozen; two teams contacted |
| 08:35 | Triage table: all noisy states on the new provider version |
| 08:50 | Pinned branch for one state: no changes; refresh-only shows no real drift |
| 09:30 | Pin rolled out via template; drift job re-run: clean |
| 10:15 | Applied changes from the two teams reviewed; one SG rule restored via a pull request |
| 11:00 | Upstream issue filed with a minimal reproduction; review scheduled |

## What changes if…

**Follow-up:** “One of the two teams that applied says ‘it's fine, the plan only removed a duplicate rule’. How do you verify?”

<details>
<summary>Answer</summary>

Don't rely on the plan's description. Compare real before and after.

1. **What happened.** Their pipeline log shows the applied plan. The cloud audit log shows the actual API calls, such as `RevokeSecurityGroupIngress`, with the exact rule.
2. **What exists now.** Describe the security group (read-only) and compare it with the previous state version in the versioned backend bucket.
3. **Who depended on it.** If a rule was removed, check whether traffic depended on it: flow logs, load balancer health checks and error rates since the apply.

If a needed rule was removed, restore it through a reviewed change, in code, on the pinned provider. A console fix would just reappear as drift later.

**Common mistake:** assuming the plan's words describe reality. If the provider misread the current state, its plan describes changes to a world that doesn't exist, and the API calls it made may have done something different.

</details>

## Practice and references

**Exercise:** Build a small fleet locally: three folders, each with a `terraform_data` resource. Give two of them a lock file showing a different version of the `hashicorp/random` provider, used with a `random_pet` resource. Write a script that prints the provider version from each lock file next to the result of `terraform plan -detailed-exitcode` (0 = no changes, 2 = changes).

<details>
<summary>Answer key</summary>

Read each `.terraform.lock.hcl` with a regular expression for `version = "..."` under the provider block. Run `terraform plan -detailed-exitcode -input=false` in each folder, and record the exit code: 0 for no changes, 1 for an error, 2 for changes. Print `folder, version, exit code`.

With identical code and stable resources, all should be 0. Change one folder's code to see a 2, and confirm the script reports it next to that folder's version.

At scale, the same script over 400 states is the triage table in the worked example.

Runs locally with no cost.

</details>

**References**

- Official: [Dependency lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock) — Reading goal: understand how lock files record exact provider versions and change with `init -upgrade`.
- Official: [terraform plan: refresh-only mode and exit codes](https://developer.hashicorp.com/terraform/cli/commands/plan) — Reading goal: separate real drift from provider behaviour and gate jobs with `-detailed-exitcode`.
- Official: [Version constraints](https://developer.hashicorp.com/terraform/language/expressions/version-constraints) — Reading goal: exclude a bad release with `!=`.
- Official: [CloudTrail event history](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html) — Reading goal: see what applies actually changed.
- Study: [Terraform AWS provider changelog](https://github.com/hashicorp/terraform-provider-aws/blob/main/CHANGELOG.md) — Reading goal: read release notes before and during an incident.

**Related:** [S-027 provider major upgrade](../03-senior/S-027-terraform-provider-major-upgrade.md) · [P-025 Terraform drift](../02-practitioner/P-025-terraform-drift-from-console-change.md) · [L-025 IaC operating model](L-025-infrastructure-as-code-operating-model.md)
