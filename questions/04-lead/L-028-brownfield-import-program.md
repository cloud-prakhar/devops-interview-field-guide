# L-028 · Run a programme to bring 3,000 hand-made resources under Terraform

> “About 3,000 production resources across 12 accounts were created by hand over five years. Audit wants them in code within two quarters, and nobody can afford an outage. Show me, hands-on, how you'd run this as a programme: inventory, batching, the import mechanics, and how you prove each batch is safe.”

**ID:** L-028 · **Band:** Lead · **Technology:** Terraform · **Style:** Hands-on · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Reliability, Security, Architecture · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Inventory before code.** A read-only scan of every account sorts each resource into one of three groups: **owned** (import), **dead** (delete instead), or **unknown owner** (escalate). Not everything should be imported.
- **Batches by owner and target state,** each with a pilot. The first batch of every resource type reveals provider quirks.
- **Mechanics at scale:**
  - `import` blocks with `for_each` over a generated map;
  - configuration from `-generate-config-out` or templates, normalised into modules;
  - narrow, commented `ignore_changes` for attributes the provider can't read back.
- **A safety proof per batch:**
  1. plan shows `N to import, 0 to add, 0 to destroy`;
  2. after apply, the next plan says “No changes”;
  3. the objects weren't restarted.
- **Programme management:** a burndown per account and team, exit criteria, and new hand-made resources blocked while you import old ones.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run it in four steps.

**1. Inventory.** A read-only script per account and resource type lists IDs, tags and last-modified information, and diffs that against what's already in Terraform state. Each unmanaged resource gets classified. Owned ones get a team and a target state. Dead ones go to their owner for deletion, not import. Unknown ones are escalated with a deadline. Typically a good share never needs importing.

**2. Stop the bleeding.** While we import, new console-created resources are blocked or flagged. That means least-privilege console roles plus a detective rule, so the backlog doesn't grow.

**3. Batches.** One owner, one state, one resource type, 20–50 resources. The inventory writes an import map, name to cloud ID. The stack has one `import` block with `for_each` over that map, and a matching resource with `for_each`. Configuration comes from a module where one exists, otherwise from `-generate-config-out` as a draft.

The first batch of each type is a pilot. It always finds quirks. In my lab, the provider couldn't read back two attributes on import, so the plan wanted replacements, and the real objects had a default the code didn't set. Each fix becomes part of the template for the following batches.

**4. Proof per batch:**
- the plan must show zero adds and zero destroys;
- after apply, the next plan must be ‘No changes’;
- we check the objects weren't restarted or modified.

Progress is a burndown: unmanaged count per account, weekly. Exit criteria: every resource managed, deleted, or explicitly excepted with an owner.”

</details>

## How it works and why

**Why inventory first.** Importing everything copies five years of mess into code. Classifying first:
- removes dead resources, which also saves cost;
- assigns owners;
- puts each resource in the right state from the start ([S-025](../03-senior/S-025-terraform-state-boundaries-split.md)), rather than importing into a monolith and splitting later.

**Import at scale.** The `import` block accepts `for_each` over a map or set, so one block can import a whole batch. The `to` address uses `each.key`. A matching resource with `for_each` over the same map receives the objects. HashiCorp also documents a bulk-import workflow that searches for existing resources and generates import configuration, where your provider supports it.

**What the pilot finds.** The kinds of issue the first batch of a resource type reveals:

| Finding | Symptom in plan | Fix |
| --- | --- | --- |
| Attribute not read on import | `# forces replacement` on an attribute you set | Narrow `ignore_changes` with a comment; check the provider's issues |
| Real object has a default the code omits | Perpetual `~` change after import | Set the attribute explicitly to the real value |
| Generated config includes noise | Huge resource blocks | Normalise into a module; keep only meaningful arguments |
| Resource belongs to someone else | Owner disputes during review | Back to the inventory; re-assign |

**Proof of safety.**
1. **Before apply:** `N to import, 0 to add, 0 to destroy`. In-place changes are allowed only if each one is understood as provider-side or harmless.
2. **After apply:** `No changes`. Anything else is a perpetual diff to fix now, before it becomes drift noise.
3. **The object itself:** same ID, same start time, no restart. Check metrics for the hour after.

```mermaid
flowchart LR
  I["Read-only inventory<br/>per account"] -->|"classify"| C{"Owned? Dead?<br/>Unknown?"}
  C -->|"dead"| D["Owner deletes"]
  C -->|"unknown"| E["Escalate with deadline"]
  C -->|"owned"| M["import_map.json<br/>per batch"]
  M -->|"for_each import + resource"| P{"Plan: N import,<br/>0 add, 0 destroy?"}
  P -->|"no: pilot finding"| F["Fix config / narrow ignore_changes;<br/>update template"]
  F -->|"replan"| P
  P -->|"yes"| A["Apply → plan 'No changes'<br/>→ object not restarted"]
  A -->|"burndown"| B["Next batch"]
  classDef inv fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class I,M inv
  class C,P gate
  class D,E,F warn
  class A,B ok
```

The diagram shows the programme loop. Inventory (blue) feeds the classification and plan gates (purple). Off-ramps and pilot fixes are amber; only safe batches reach apply and the next batch (green).

## Worked example

**A pilot batch, for real** (Terraform 1.15.6, `kreuzwerker/docker` v3.9.0). Four hand-made containers stand in for cloud resources: three owned by the payments team, one with no owner label.

```text
$ docker run -d --name l028-billing --label team=payments --restart unless-stopped --memory 64m alpine:3.20 sleep 3600
... (ledger, search the same) ...
$ docker run -d --name l028-scratch alpine:3.20 sleep 3600
```

**Inventory (read-only), writing the import map:**

```python
"""Read-only inventory: list candidate containers and write an import map for owned ones."""
import json, subprocess
rows = [json.loads(l) for l in subprocess.run(
    ["docker", "ps", "-a", "--filter", "name=l028-", "--format", "{{json .}}"],
    capture_output=True, text=True, check=True).stdout.splitlines()]
owned, unowned = {}, []
for r in rows:
    name = r["Names"].removeprefix("l028-")
    if "team=payments" in r["Labels"]:
        cid = subprocess.run(["docker", "inspect", "-f", "{{.Id}}", r["Names"]],
                             capture_output=True, text=True, check=True).stdout.strip()
        owned[name] = cid
    else:
        unowned.append(r["Names"])
json.dump(owned, open("import_map.json", "w"), indent=2, sort_keys=True)
print(f"owned: {sorted(owned)}  unowned (needs an owner decision): {unowned}")
```

```text
owned: ['billing', 'ledger', 'search']  unowned (needs an owner decision): ['l028-scratch']
```

**One import block for the whole batch:**

```hcl
locals {
  imports = jsondecode(file("${path.module}/import_map.json"))
}

import {
  for_each = local.imports
  to       = docker_container.svc[each.key]
  id       = each.value
}

resource "docker_container" "svc" {
  for_each    = local.imports
  name        = "l028-${each.key}"
  image       = "alpine:3.20"
  command     = ["sleep", "3600"]
  restart     = "unless-stopped"
  memory      = 64
  memory_swap = 128 # Docker default (2x memory) on these hand-made containers
  labels {
    label = "team"
    value = "payments"
  }
  lifecycle {
    # Provider does not read env or labels back on import (found in the pilot batch; see P-027).
    ignore_changes = [env, labels]
  }
}
```

**What the pilot found, in order:**

```text
# first plan (ignore_changes = [env] only, no memory_swap):
  # docker_container.svc["billing"] must be replaced
      + labels { # forces replacement
Plan: 3 to import, 3 to add, 0 to change, 3 to destroy.          <- stop

# after adding labels to ignore_changes:
Plan: 3 to import, 0 to add, 3 to change, 0 to destroy.
Apply complete! Resources: 3 imported, 0 added, 3 changed, 0 destroyed.
billing started before=2026-12-22T14:26:48.914258277Z after=2026-12-22T14:26:48.914258277Z

# but the next plan was not clean:
      - memory_swap = 128 -> null                                  <- perpetual diff
Plan: 0 to add, 3 to change, 0 to destroy.

# after setting memory_swap = 128 to match reality:
No changes. Your infrastructure matches the configuration.
```

The three findings (labels not read on import, env not read on import, and an unset default) are now part of the template. The next batches of containers start clean. Containers and state were removed afterwards.

**Burndown tracking** (illustrative):

| Week | Unmanaged | Imported | Deleted (dead) | Escalated |
| --- | --- | --- | --- | --- |
| 0 | 3,000 | 0 | 0 | 0 |
| 4 | 2,310 | 420 | 230 | 40 |
| 12 | 820 | 1,650 | 470 | 60 |
| 24 | 0 | 2,380 | 560 | 60 → excepted with owners |

## What changes if…

**Follow-up:** “Halfway through, a batch import causes a 10-minute outage. A load balancer listener was replaced, even though the plan reviewer approved it. What changes in the programme?”

<details>
<summary>Answer</summary>

Fix the gate, not just the batch.

1. **Make the safety rule automatic.** A CI check on the plan JSON fails any import batch with a `delete` action ([S-026](../03-senior/S-026-ci-plan-wants-to-destroy-prod-database.md)). Reviewers shouldn't have to spot one `-/+` among 50 resources.
2. **Read the review.** Why was it approved? Probably a large plan and time pressure. Cap batch size so plans stay readable.
3. **Repeat the pilot rule.** Treat each new resource type, and each new provider version, as needing a pilot of one or two resources first.
4. **Fix the listener properly.** Match its config to reality, or `ignore_changes` with a reason, in a reviewed change.
5. **Communicate.** Post a short incident review to all teams in the programme, explaining what changed in the process and why.

**Common mistake:** slowing everything down with more manual review. Automated plan checks catch replacements reliably. Humans should review intent and ownership, not hunt for symbols.

</details>

## Practice and references

**Exercise:** Reproduce the pilot with four containers. Run the inventory script, then plan the import with `ignore_changes = [env]` only. Fix each finding one at a time until the post-apply plan says “No changes”. Write down every finding as a template rule.

<details>
<summary>Answer key</summary>

With `kreuzwerker/docker` v3.9.0, expect these findings:
1. `labels` forcing replacement: add it to `ignore_changes` with a comment.
2. After apply, a perpetual `memory_swap = 128 -> null`: set `memory_swap = 128` explicitly.

Then the final plan is `No changes`, and `docker inspect -f '{{.State.StartedAt}}'` is unchanged. Your template rules: “always ignore env and labels on imported containers; always set memory_swap to the real value”.

Runs locally; `terraform destroy` and `docker rm -f` clean up. No cloud cost.

</details>

**References**

- Official: [import block reference](https://developer.hashicorp.com/terraform/language/block/import) — Reading goal: use `for_each` on import blocks for batches.
- Official: [Import resources overview](https://developer.hashicorp.com/terraform/language/import) — Reading goal: compare single, generated and bulk import workflows.
- Official: [Generating configuration](https://developer.hashicorp.com/terraform/language/import/generating-configuration) — Reading goal: use generated config as a draft, knowing it's experimental.
- Official: [lifecycle: ignore_changes](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle) — Reading goal: scope exceptions to specific attributes.
- Study: [Docker provider docker_container resource](https://registry.terraform.io/providers/kreuzwerker/docker/latest/docs/resources/container) — Reading goal: reproduce the pilot locally.

**Related:** [P-027 import blocks](../02-practitioner/P-027-terraform-import-blocks.md) · [S-025 state boundaries](../03-senior/S-025-terraform-state-boundaries-split.md) · [L-025 IaC operating model](L-025-infrastructure-as-code-operating-model.md)
