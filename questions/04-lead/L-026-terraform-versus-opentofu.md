# L-026 · Terraform or OpenTofu: making the call for a whole organisation

> “Legal flagged our Terraform licence, a vendor pitched OpenTofu, and 60 teams have 400 states on Terraform today. The CTO wants a recommendation in two weeks: stay, switch, or support both. How do you decide, and what would you actually test?”

**ID:** L-026 · **Band:** Lead · **Technology:** Terraform · **Style:** Decision · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Security, Cost · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You **separate the questions:**
  - Licence: is our use affected? That's Legal's answer, not a guess.
  - Features we depend on, or want.
  - Ecosystem: providers, modules, CI, our HCP Terraform or other platform.
  - Long-term risk, and migration cost.
- You know the **facts that matter.**
  - Terraform is under the Business Source License 1.1. OpenTofu is MPL-2.0, under the Linux Foundation.
  - OpenTofu aims to stay compatible with Terraform configuration and state, but the two are diverging. Each now has features the other lacks.
- **Evidence from a test, not opinion.** Run real configurations and state through both, including the lock file and registry differences, and switch back.
- **A reversible, staged decision:**
  - pin the tool per state;
  - avoid tool-only features until you commit;
  - set explicit exit criteria.
- **No hidden “support both forever” cost.** Two toolchains double testing, docs and on-call knowledge.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd frame it as four questions, with owners:
1. **Licence:** Legal reads the BUSL terms against how we use Terraform. Internal use for our own infrastructure is a different situation from embedding it in a product we sell. If we're not affected, licence alone isn't a reason to move.
2. **Features:** list what we use or plan to use. On the OpenTofu side, built-in state and plan encryption, for example. On the Terraform side, newer features and the HCP Terraform integration if we rely on it. Each tool has things the other doesn't.
3. **Ecosystem:** our CI, policy tooling, the providers we use from each registry, private modules, and the support contract.
4. **Risk and cost:** vendor direction, community health, and the cost of migrating 400 states and retraining 60 teams.

Then a two-week technical spike on representative states: a big AWS one, one with complex modules, one using the newest features we rely on. I'd run them through OpenTofu and back. In my own test, OpenTofu read Terraform 1.15 state with no changes, remapped providers to its registry, and wrote state stamped with its own version. Going back to Terraform needed a fresh `init`, because the lock file now listed providers from both registries.

My likely recommendation, if Legal says we're fine: stay on Terraform for now. Pin versions, write a portability rule (no tool-only features without approval), and re-check every six months. If Legal says we're exposed, or we need a feature only one side has, migrate in waves with the spike results as the runbook. Whichever we choose, one tool per state and no indefinite dual support.”

</details>

## How it works and why

**Licensing facts.**
- **Terraform** (the CLI from HashiCorp, now part of IBM after the acquisition completed on 27 February 2025) is licensed under the **Business Source License 1.1**, according to its repository's LICENSE file.
- **OpenTofu** is licensed under **MPL-2.0** and is a Linux Foundation project. Its FAQ describes it as a response to HashiCorp's switch from an open-source licence to the BUSL, and says moving it to the Linux Foundation reduces the risk of further licence changes.
- **What the BUSL permits for your use case is a legal question.** Get Legal's written view rather than relying on blog posts.

**Compatibility, and where they differ.**
- **Code and state.** OpenTofu's migration guide says most Terraform code works without modification, and recommends following the guide step by step: back up state, then test with a small change.
- **Divergence.** Both projects add features independently. OpenTofu has state and plan encryption built in, for example. Terraform's newer language features and HCP Terraform integrations may not exist in OpenTofu. Every tool-only feature you adopt raises the cost of switching later.
- **Registries.** OpenTofu installs providers from `registry.opentofu.org`, and the lock file records the registry host. Moving between tools touches the lock file. In the real test below, the lock file ended up listing both hosts.

**Decision matrix** (fill in with your own evidence):

| Factor | Stay on Terraform | Move to OpenTofu | Support both |
| --- | --- | --- | --- |
| Licence exposure (from Legal) | Fine if Legal says use is permitted | Removes BUSL question | Removes it only for migrated states |
| Features we depend on | Keep Terraform-only ones | Gain OpenTofu-only ones; lose Terraform-only ones | Lowest common denominator |
| Platform (HCP Terraform, CI, policy) | No change | Re-validate all integrations | Double integration and testing |
| Migration cost | None | 400 states, docs, training | Ongoing |
| Reversibility | High, if no tool-only features are adopted | Medium; diverges over time | Low clarity |

```mermaid
flowchart TD
  L{"Legal: is our use<br/>affected by BUSL?"} -->|"yes"| M["Plan staged migration<br/>(spike = runbook)"]
  L -->|"no"| F{"Need a feature only<br/>one tool has?"}
  F -->|"OpenTofu-only"| M
  F -->|"none critical"| S["Stay on Terraform<br/>pin versions, portability rule,<br/>re-check in 6 months"]
  F -->|"Terraform-only"| S
  M -->|"per wave: back up state,<br/>switch, plan = no changes"| W["Waves: low-risk states first"]
  classDef q fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef stay fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef move fill:#dcfce7,stroke:#15803d,color:#14532d
  class L,F q
  class S stay
  class M,W move
```

The diagram puts Legal's answer first (purple questions). Either branch ends in a clear, single-tool outcome: stay with guard rails (blue) or migrate in waves (green).

## Worked example

**A real round trip between the tools.** Terraform 1.15.6 and OpenTofu 1.13.12 (the `ghcr.io/opentofu/opentofu` container image); the `hashicorp/random` provider and a built-in resource. No cloud account was needed.

```hcl
terraform {
  required_providers {
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
}
resource "random_pet" "name" {}
resource "terraform_data" "app" { input = random_pet.name.id }
```

1. Apply with Terraform:

```text
- Installed hashicorp/random v3.9.1 (signed by HashiCorp)
Apply complete! Resources: 2 added, 0 changed, 0 destroyed.
```

2. Switch the same folder to OpenTofu:

```text
$ tofu init
- Reusing previous version of hashicorp/random from the dependency lock file
- Installed hashicorp/random v3.9.1 (signed, key ID 0C0AF313E5FD9F80)
  - registry.terraform.io/hashicorp/random => registry.opentofu.org/hashicorp/random
$ tofu plan
No changes. Your infrastructure matches the configuration.
$ tofu apply
Apply complete! Resources: 0 added, 0 changed, 0 destroyed.
state now written by 1.13.12 serial 4
```

3. Switch back to Terraform:

```text
$ terraform plan
Error: Inconsistent dependency lock file
  - provider registry.terraform.io/hashicorp/random: required by this configuration but no version is selected
$ terraform init
- Installed hashicorp/random v3.9.1 (signed by HashiCorp)
- Reusing previous version of registry.opentofu.org/hashicorp/random
$ terraform plan
No changes. Your infrastructure matches the configuration.
$ grep '^provider' .terraform.lock.hcl
provider "registry.opentofu.org/hashicorp/random" {
provider "registry.terraform.io/hashicorp/random" {
```

What the spike tells you:
- **Simple state moved both ways cleanly**, even after the other tool had applied and written to it.
- **Lock files need care.** Mixed registry entries are confusing in review. Decide which tool owns each state and keep its lock file clean.
- **The real risks are elsewhere:** features one side lacks, and platform integrations. Repeat the spike with your largest and most feature-heavy states.

## What changes if…

**Follow-up:** “Six months after you decided to stay, a team adopts an OpenTofu-only feature for their new service ‘because it's better’. Now what?”

<details>
<summary>Answer</summary>

Treat it as a breach of the portability rule, and handle it calmly and transparently.

1. **Understand why.** If the feature solves a real problem, such as state encryption for a sensitive workload, that's evidence for re-opening the decision. It isn't something to block quietly.
2. **Contain it.** That state is now OpenTofu-owned. Record it in the inventory, make sure CI runs the right binary for it, and document how to support it on-call.
3. **Re-check the decision with the new evidence.** Either approve a small, explicitly supported OpenTofu estate, or ask the team to move back using a Terraform alternative, with help.

Make the rule enforceable: a CI check that the declared tool for each state matches the binary used, and a code-review flag for tool-only syntax.

**Common mistake:** letting both tools spread with no inventory. Within a year nobody knows which states need which binary, and an incident responder runs the wrong one against production state.

</details>

## Practice and references

**Exercise:** Repeat the round trip with a configuration you own (a local one is fine), and record: does the plan stay at “No changes” both ways, what happens to `.terraform.lock.hcl`, and which `terraform_version` the state records after each tool applies.

<details>
<summary>Answer key</summary>

For simple configurations you should see “No changes” in both directions. The lock file gains entries for both `registry.terraform.io` and `registry.opentofu.org`. The state's `terraform_version` field records whichever tool last wrote it; in the real test above, it read `1.13.12` after OpenTofu applied.

Differences appear when configuration uses features one tool lacks, or when a provider version exists in one registry but not the other. Note any of those as migration risks.

Running locally costs nothing. Back up `terraform.tfstate` before trying this on anything that matters.

</details>

**References**

- Official: [OpenTofu FAQ](https://opentofu.org/faq/) — Reading goal: understand OpenTofu's origin, governance and compatibility stance.
- Official: [Migrating to OpenTofu from Terraform](https://opentofu.org/docs/intro/migration/) — Reading goal: follow the backup-and-test migration steps.
- Official: [OpenTofu state and plan encryption](https://opentofu.org/docs/language/state/encryption/) — Reading goal: see an example of a feature only one tool provides.
- Official: [Dependency lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock) — Reading goal: understand how the lock file records provider sources.
- Study: [Terraform LICENSE file](https://github.com/hashicorp/terraform/blob/main/LICENSE) — Reading goal: read the Business Source License terms with Legal.
- Study: [IBM completes acquisition of HashiCorp](https://newsroom.ibm.com/2025-02-27-ibm-completes-acquisition-of-hashicorp,-creates-comprehensive,-end-to-end-hybrid-cloud-platform) — Reading goal: note the change in ownership as context for vendor-risk discussions.

**Related:** [S-027 provider major upgrade](../03-senior/S-027-terraform-provider-major-upgrade.md) · [S-025 state boundaries](../03-senior/S-025-terraform-state-boundaries-split.md)
