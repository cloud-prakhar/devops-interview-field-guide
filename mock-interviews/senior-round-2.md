# Senior mock interview · Round 2

A 50-minute round for candidates with 5–8 years of experience. It mixes a blocked cluster upgrade, a dangerous Terraform plan, a data-exfiltration design on Google Cloud and a database resilience decision on Azure.

[← Mock interviews](README.md) · [Home](../README.md) · [Senior questions](../questions/03-senior/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–11 min | [S-034 · A PodDisruptionBudget blocks a node drain during an upgrade](../questions/03-senior/S-034-kubernetes-pdb-blocks-node-drain.md) | Incident |
| 11–22 min | [S-026 · The CI plan says it will destroy the production database](../questions/03-senior/S-026-ci-plan-wants-to-destroy-prod-database.md) | Incident |
| 22–35 min | [S-047 · Guarding a Google Cloud data platform with organization policies and VPC Service Controls](../questions/03-senior/S-047-google-cloud-vpc-service-controls-org-policy.md) | Architecture |
| 35–46 min | [S-045 · Azure SQL: zone redundancy, failover groups, or both?](../questions/03-senior/S-045-azure-sql-zone-redundancy-versus-failover-groups.md) | Decision |
| 46–50 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After S-034:** “The owning team is unreachable, it's a managed upgrade window, and the platform will force-evict after its timeout anyway. Do you wait?”

<details>
<summary>Answer</summary>

Don't wait passively, and don't force blindly. Use the time to make the forced eviction safe, or to avoid it:
- **Check what will happen:** how many replicas, whether they're Ready, and whether the other replicas are spread across nodes that aren't being drained. If the Pods are already unhealthy, evicting them changes little.
- **Safe moves:** scale the Deployment up by one, so the budget allows a disruption, or cordon and wait for capacity elsewhere. Both are reversible.
- **If neither is possible,** pause the upgrade if the platform allows it, and escalate through the owning team's on-call path.
- **Record the decision either way,** and afterwards add the policy check that rejects budgets allowing zero disruptions.

</details>

**After S-026:** “You find the cause: an empty variable file made a `for_each` map empty. Someone proposes `lifecycle { prevent_destroy = true }` as the fix. Is that enough?”

<details>
<summary>Answer</summary>

It's one useful layer, but not enough:
- `prevent_destroy` makes a plan that would destroy the resource fail. That's good, but it lives in the same code that can be changed or removed in the same pull request, and it doesn't stop deletion outside Terraform.
- **Add the other layers:**
  - fail fast when required inputs are empty (variable validation, or a CI check that the variable file exists and is non-empty);
  - cloud-side deletion protection on the database;
  - an automated plan guard in CI that blocks deletes of protected resource types;
  - a human approval for any plan that contains a destroy.
- **Fix the root cause in the pipeline:** why could CI run with an empty file at all?

</details>

**After S-047:** “Enforcement goes live. A week later a quarterly export job fails with a perimeter denial. It didn't appear in the dry-run logs. Why, and what do you change in the rollout process?”

<details>
<summary>Answer</summary>

Dry run only logs requests that actually happen while it runs. A quarterly job didn't run during a few weeks of dry run, so there was nothing to log.
- **Now:** use the denial's unique identifier to find the audit entry, confirm the flow is legitimate, and add a narrow egress rule for that identity, service and destination.
- **Process changes:**
  - an inventory of scheduled jobs and their data flows *before* the dry run, including monthly, quarterly and annual ones;
  - run those jobs (or a test version) during the dry-run window;
  - keep the dry-run configuration for future changes, so new rules are tested the same way.

</details>

**After S-045:** “The business now says the RPO must be zero for a regional outage too. What changes, and what would you tell them?”

<details>
<summary>Answer</summary>

Failover groups replicate asynchronously, so their RPO for a regional failure can be above zero, depending on replication lag. Zone redundancy gives RPO 0, but only for zone failures. Neither combination guarantees zero data loss if a whole region is lost suddenly.

What I'd tell them:
- **Quantify first:** measure actual replication lag. If it's typically seconds, the real exposure may be small. Ask which data truly can't lose a single transaction.
- **If it really must be zero:** that takes synchronous replication across regions, which means a different design (for example a database built for that, or application-level dual writes with reconciliation), with higher write latency and cost.
- **Make the trade-off explicit,** in a decision record with costs, rather than promising zero with the current design.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Contains risk first, reasons from the mechanism (eviction API, plan reasons, dry-run semantics, replication mode), layers prevention, and states trade-offs with numbers or explicit limits |
| 2 — Acceptable | Right answers but single-layer fixes, or no explicit trade-off |
| 1 — Concern | Forces past safeguards without assessment, treats one guard as sufficient, removes a perimeter to restore service, or promises RPO 0 with asynchronous replication |

Also note:
- **Layered thinking:** does the candidate add guards at more than one level?
- **Process:** do they fix the process that let the problem through, not only the instance?
- **Honesty:** do they say clearly when a requirement can't be met with the current design?

A strong Senior candidate is comfortable saying “that isn't possible with this design; here's what it would take”.
