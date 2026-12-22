# S-027 · Upgrade a Terraform provider across a major version safely

> “We're two major versions behind on our cloud provider, across 40 states. Dependabot keeps opening bumps nobody dares merge. Plan the upgrade for me hands-on: what do you run, what do you look for, and how do you roll back if it goes wrong?”

**ID:** S-027 · **Band:** Senior · **Technology:** Terraform · **Style:** Hands-on · **Roles:** Cloud Platform, DevOps · **Domains:** Reliability, Architecture · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **One major version at a time,** following the provider's upgrade guide, in a dedicated pull request with no feature changes mixed in.
- You know the **mechanics:**
  - the version constraint in `required_providers`;
  - `.terraform.lock.hcl`, which pins the actual version;
  - `terraform init -upgrade` to move the lock;
  - lock hashes for every platform CI and laptops use.
- The **acceptance test** is a plan per state showing **no changes**, or only understood ones. Deprecation warnings get fixed in the same pull request.
- You know that **rollback is not just reverting the version**. Once an apply with the new provider writes state, older provider versions refuse to read it. **Back up state** (versioned bucket) before the first apply.
- **Rollout:** low-risk states first, canary production states, then the rest, tracked in a list.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd go one major version at a time. For each version:

1. **Read the provider's upgrade guide.** List the removed arguments, renamed resources and changed defaults that affect our code. A search of our repositories tells us which states use them.
2. **Open a dedicated pull request per state, or per group of similar states.** Change the constraint, for example `~> 5.0` to `~> 6.0`, then run `terraform init -upgrade`, which rewrites the lock file. Run `terraform providers lock` with each platform we use, so CI on Linux and laptops on macOS agree on hashes.
3. **Plan every environment** and read it. The goal is ‘No changes’. Anything else is either a code fix from the guide, or a provider behaviour change I need to understand. A `# forces replacement` on a stateful resource blocks the upgrade until it's explained. Fix deprecation warnings now, because they become errors in the next major.
4. **Before the first apply, make sure the state bucket has versioning and I know the current version ID.** The first apply with the new provider upgrades the stored schema. After that, going back to the old provider fails with ‘Resource instance managed by newer provider version’. Rollback means restoring the previous state object together with the old lock file, not just reverting code.
5. **Roll out:** dev and sandbox states first, then a couple of production canaries, then the rest. A tracking issue lists all 40 states and their status.

To stop this happening again: take each major within a quarter of release, and merge minor bumps weekly so we never fall far behind.”

</details>

## How it works and why

**Two places control the version.**
- **The constraint** in `required_providers` (for example `version = "~> 6.0"`) says which versions are acceptable.
- **The dependency lock file** `.terraform.lock.hcl` records the exact version chosen and its checksums. HashiCorp says to commit it to version control so dependency changes are reviewed like code.
- **Changing the constraint is not enough.** `terraform init` keeps the locked version, and if it no longer matches the constraint, Terraform stops with “Inconsistent dependency lock file”. `terraform init -upgrade` selects the newest version that matches and rewrites the lock.
- **`terraform providers lock -platform=linux_amd64 -platform=darwin_arm64`** records checksums for every platform you use, so a lock created on one machine works in CI.

**State schemas change with providers.** Each resource in state carries a `schema_version`. A newer provider upgrades it in memory when planning, and writes the upgraded form on the next apply, even an apply with zero changes. Older providers then refuse to read it. That's why state backups and a known-good state version come before the first apply.

**What to look for in the plan.**

| Plan shows | Meaning | Action |
| --- | --- | --- |
| No changes | Clean upgrade | Apply to record the new schema |
| `Warning: Attribute Deprecated` | Works now, breaks next major | Fix in this pull request |
| `~` in-place changes you didn't write | New defaults or normalisation | Check the upgrade guide; set values explicitly if needed |
| `-/+` with `# forces replacement` | Behaviour change on a create-only attribute | Stop; resolve before applying |
| Errors about removed arguments | Breaking change | Code change from the upgrade guide |

The diagram shows one state's upgrade. Prepare (blue), then gate on the plan (purple), then record and roll out (green). The dashed red path is rollback, which needs the saved state version as well as the old lock file.

```mermaid
flowchart LR
  G["Read upgrade guide;<br/>grep affected code"] -->|"PR"| U["Constraint ~> 6.0<br/>init -upgrade<br/>providers lock -platform..."]
  U -->|"plan each env"| P{"No changes,<br/>no warnings?"}
  P -->|"fix code"| U
  P -->|"yes"| B["Note state version ID<br/>(versioned bucket)"]
  B -->|"apply (schema upgraded)"| R["Roll out: dev → canary prod → rest"]
  R -.->|"problem"| RB["Restore previous state version<br/>+ old lock file"]
  classDef prep fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class G,U prep
  class P gate
  class B,R ok
  class RB bad
```

## Worked example

**A real major upgrade and a failed rollback** (Terraform 1.15.6, `hashicorp/random` 2.3.1 → 3.9.1, no cloud account needed).

```hcl
terraform {
  required_providers {
    random = { source = "hashicorp/random", version = "~> 2.3" }
  }
}
resource "random_string" "suffix" {
  length  = 8
  special = false
  number  = true
}
resource "random_password" "db" {
  length = 20
}
```

**Step 1: on 2.3.1, apply and look at the lock and the state.**

```text
- Installed hashicorp/random v2.3.1 (signed by HashiCorp)
provider "registry.terraform.io/hashicorp/random" {
  version     = "2.3.1"
  constraints = "~> 2.3"
schema_version in state: random_password 0, random_string 1
```

**Step 2: change the constraint to `~> 3.6` and plan without `-upgrade`.**

```text
Error: Inconsistent dependency lock file
  - provider registry.terraform.io/hashicorp/random: locked version selection 2.3.1
    doesn't match the updated version constraints "~> 3.6"
```

**Step 3: `terraform init -upgrade`, then plan.**

```text
- Installed hashicorp/random v3.9.1 (signed by HashiCorp)
No changes. Your infrastructure matches the configuration.
Warning: Attribute Deprecated
  with random_string.suffix,
   9:   number  = true
**NOTE**: This is deprecated, use `numeric` instead.
```

Fix the deprecation (`numeric = true`); the plan is still clean. Apply:

```text
Apply complete! Resources: 0 added, 0 changed, 0 destroyed.
schema_version in state: random_password 3, random_string 2
```

The apply changed no infrastructure, but it rewrote state in the new schema.

**Step 4: try rolling back** by restoring `~> 2.3` and `number = true`, then `init -upgrade` to 2.3.1:

```text
Error: Resource instance managed by newer provider version
The current state of random_password.db was created by a newer provider
Error: Resource instance managed by newer provider version
The current state of random_string.suffix was created by a newer provider
```

Rollback after an apply needs the **previous state object** from the versioned bucket, plus the old code and lock file. With an S3 backend, restore the earlier object version of the state key, in a planned operation with the lock held.

## What changes if…

**Follow-up:** “The upgraded plan for one production state shows `-/+` on a load balancer listener with `# forces replacement` on an attribute you never set. Everything else is clean. Ship it?”

<details>
<summary>Answer</summary>

No. Replacing a listener drops traffic for its duration.

1. **Find the attribute and check the upgrade guide.** It's often a new default or a changed normalisation, for example a default protocol policy or a case change.
2. **Set the attribute explicitly** to the value the real resource has today. Get it from the console or a read-only CLI `describe` call. The plan should then show no change, or an in-place one.
3. **If the provider truly can't update it in place, and the new value is required,** schedule the replacement as its own change: create-before-destroy where possible, in a maintenance window, with a rollback plan.

Keep this state on the old provider version, which the lock file allows, until the fix is merged. Other states can proceed.

**Common mistake:** applying “because the guide said there might be changes”. The upgrade guide lists possible breaking changes; your plan tells you which ones actually hit you. Each unexplained `-/+` is a decision, not noise.

</details>

## Practice and references

**Exercise:** Reproduce the random provider upgrade. Before the apply on 3.x, copy `terraform.tfstate` to `before.tfstate`. After the failed rollback, restore `before.tfstate` and plan again on 2.3.1.

<details>
<summary>Answer key</summary>

With `before.tfstate` restored as `terraform.tfstate` (written by 2.3.1, schema versions 0 and 1), the plan on 2.3.1 works again and shows `No changes`.

That's the local equivalent of restoring the previous object version of the state key in a versioned S3 or GCS bucket, or the previous blob version in Azure Storage. It's also why “note the state version ID before the first apply” is part of the runbook.

Runs locally with no cost.

</details>

**References**

- Official: [Dependency lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock) — Reading goal: understand how `init -upgrade` changes selections and why the file is committed.
- Official: [terraform providers lock](https://developer.hashicorp.com/terraform/cli/commands/providers/lock) — Reading goal: record checksums for every platform you use.
- Official: [Version constraints](https://developer.hashicorp.com/terraform/language/expressions/version-constraints) — Reading goal: choose constraints that allow minors but not majors.
- Official: [Backend type: s3](https://developer.hashicorp.com/terraform/language/backend/s3) — Reading goal: confirm the versioning recommendation for state recovery.
- Study: [AWS provider version 6 upgrade guide](https://github.com/hashicorp/terraform-provider-aws/blob/main/website/docs/guides/version-6-upgrade.html.markdown) — Reading goal: see what a real major-version guide lists and how to search your code for it.

**Related:** [S-026 CI plan wants to destroy the prod database](S-026-ci-plan-wants-to-destroy-prod-database.md) · [P-026 module design and versioning](../02-practitioner/P-026-terraform-module-design-and-versioning.md) · [F-026 Terraform state and locking](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md)
