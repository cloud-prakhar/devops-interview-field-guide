# Practitioner mock interview · Round 2

A 45-minute round for candidates with 2–5 years of experience. It mixes Kubernetes scheduling, a safe Ansible rollout, keyless access on GKE and a BigQuery cost decision.

[← Mock interviews](README.md) · [Home](../README.md) · [Practitioner questions](../questions/02-practitioner/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–10 min | [P-035 · Pods stuck in Pending](../questions/02-practitioner/P-035-kubernetes-pods-stuck-pending.md) | Incident |
| 10–21 min | [P-041 · Roll out an Ansible change in batches that stops when hosts fail](../questions/02-practitioner/P-041-ansible-rolling-update-serial-max-fail-percentage.md) | Hands-on |
| 21–32 min | [P-048 · GKE Workload Identity Federation: reading Cloud Storage without keys](../questions/02-practitioner/P-048-google-cloud-gke-workload-identity-to-gcs.md) | Hands-on |
| 32–43 min | [P-049 · BigQuery costs: partition, cluster or rewrite the dashboard?](../questions/02-practitioner/P-049-google-cloud-bigquery-partition-cluster-cost.md) | Decision |
| 43–45 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After P-035:** “The event says `0/6 nodes are available: 6 Insufficient cpu`, but the nodes' dashboards show 30% CPU use. How can both be true?”

<details>
<summary>Answer</summary>

The scheduler doesn't look at actual usage. It compares the Pod's CPU **request** with each node's allocatable CPU minus the requests of Pods already placed there.
- If existing Pods request much more than they use, nodes look idle but are “full” to the scheduler.
- **Fix the cause:** right-size requests from observed usage, starting with the biggest over-requesters, and check the new Pod's own request isn't inflated.
- A cluster autoscaler would add a node only if a new node could fit the Pod. It also works from requests, so over-requesting makes the cluster bigger than it needs to be.

</details>

**After P-041:** “Your play uses `serial: 4` and `max_fail_percentage: 25`. In the second batch, one host fails its health check. What happens, and is that what you want?”

<details>
<summary>Answer</summary>

One failure in a batch of 4 is exactly 25%. The threshold has to be *exceeded*, so the play continues: the failed host is dropped and the next batches go ahead.
- If the intent was “stop at the first failure”, use `max_fail_percentage: 0`.
- If one failure per batch is acceptable but two isn't, 25 with batches of 4 does that. Write the intent next to the setting so the next person doesn't have to work it out.
- Either way, the failed host already has the new version and is out of the load balancer if the play removed it. Someone has to repair it or roll it back; the play stopping doesn't undo anything.

</details>

**After P-048:** “The pod still reads the bucket with the old service account even after you enabled Workload Identity Federation and granted the role to the KSA. Why?”

<details>
<summary>Answer</summary>

Most likely Application Default Credentials (ADC) still find the old key first:
- ADC checks the `GOOGLE_APPLICATION_CREDENTIALS` variable before the metadata server. If the Deployment still sets it and mounts the key Secret, the key wins.
- **Check inside the pod:** whether that variable is set, and which identity the metadata server reports.
- **Fix:** remove the variable and the Secret mount, then redeploy. Confirm in audit logs that the bucket reads now come from the KSA principal.
- Only then disable and delete the old key.

</details>

**After P-049:** “After partitioning, the bill drops, but one analyst's queries still scan the whole table. What would you look for in their SQL?”

<details>
<summary>Answer</summary>

Filters that BigQuery can't use for partition pruning:
- **No filter on the partitioning column at all,** for example filtering only on a different timestamp column. `require_partition_filter` would reject these queries outright.
- **A filter that depends on another query's result,** such as a subquery or a join, so the partitions to read aren't known in advance.
- **`SELECT *`** across many columns, which still costs a lot within the partitions read.

Confirm with a dry run and with `total_bytes_billed` in the jobs view. Then pair with the analyst on one query, and share the pattern with the team.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Explains the mechanism (requests versus usage, per-batch thresholds, ADC order, pruning), proposes a specific fix and a way to verify it, and mentions the safe order of steps |
| 2 — Acceptable | Correct fix, but vague about why it works or how to confirm it |
| 1 — Concern | Adds nodes for a request problem, disables the failure threshold, keeps the key “just in case”, or proposes capacity pricing before fixing scans |

Also note:
- **Precision:** does the candidate name the field, setting or metric that proves the point?
- **Safety:** do they remove the old credential only after verifying the new path?
- **Cost awareness:** do they quantify the saving, even roughly?

A strong Practitioner candidate moves from symptom to mechanism quickly and always says how they'd check the fix worked.
