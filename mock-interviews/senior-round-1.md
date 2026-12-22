# Senior mock interview · Round 1

A 50-minute round for candidates with 5–8 years of experience. It mixes an incident the candidate must lead, a capacity decision, a data-store incident and a security incident.

[← Mock interviews](README.md) · [Home](../README.md) · [Senior questions](../questions/03-senior/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–12 min | [S-008 · 5xx errors after a deploy behind CloudFront and an ALB](../questions/03-senior/S-008-5xx-after-deploy-behind-cloudfront.md) | Incident |
| 12–24 min | [S-002 · How much capacity do you need to survive losing a zone?](../questions/03-senior/S-002-capacity-for-zone-loss.md) | Decision |
| 24–35 min | [S-005 · Why is DynamoDB throttling when the table is far below its capacity?](../questions/03-senior/S-005-dynamodb-hot-partition.md) | Incident |
| 35–46 min | [S-010 · An AWS access key was pushed to a public repository](../questions/03-senior/S-010-secret-pushed-to-public-repository.md) | Incident |
| 46–50 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After S-008:** “Your canary now checks ELB 5xx. What other signal would have caught this before customers did?”

<details>
<summary>Answer</summary>

A synthetic check through the full path (CloudFront to ALB to target) running every minute, alerting on error rate rather than a single failure. Also a deploy-time comparison of server settings: a test that asserts the app's keep-alive timeout is greater than the load balancer's idle timeout, so a runtime upgrade that changes the default fails in CI. The general lesson: alert on what the customer experiences, and test configuration invariants explicitly.

</details>

**After S-002:** “Your four-zone option assumes all four zones have the instance type you need. How do you check, and what if one doesn't?”

<details>
<summary>Answer</summary>

Check instance type availability per zone (for example `aws ec2 describe-instance-type-offerings --location-type availability-zone-id`) and remember that zone IDs, not names, are consistent across accounts. If one zone lacks the type, use an Auto Scaling group with several instance types of similar capacity (a mixed-instances policy) so every zone can launch something, and size by capacity units rather than instance count. Recheck the static-stability arithmetic with the smallest allowed type.

</details>

**After S-005:** “After sharding the counter, someone proposes a GSI on `sale_id` to list all orders for a sale. What do you warn them about?”

<details>
<summary>Answer</summary>

A GSI keyed only by `sale_id` recreates the hot key on the index: every order in the flash sale writes the same GSI partition key value. AWS documents that if a GSI lacks write capacity, writes to the base table are throttled too, so the index would throttle the main write path. Shard the GSI key the same way (`sale_id#shard`) and query all shards, or build the list asynchronously from a stream.

</details>

**After S-010:** “CloudTrail shows the key was used from an unknown IP to call `ListBuckets` and `GetObject` on a bucket with customer data before you deactivated it. What changes?”

<details>
<summary>Answer</summary>

This is now a possible **data breach**, not only a credential incident. Escalate to the security incident process and involve legal and privacy owners, because notification duties may apply. Preserve evidence (CloudTrail, S3 server access logs or CloudTrail data events if enabled), work out exactly which objects were read and when, and assess the data involved. Keep the key inactive, review the account for persistence (new users, keys, roles, policies), and document the timeline. Technical containment continues, but the decisions now include people outside engineering.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Leads (roles, mitigation first), localises with layer-specific evidence, quantifies (capacity, cost, error budget), and closes with prevention and communication |
| 2 — Acceptable | Technically right but reactive: no explicit roles, mitigation or numbers |
| 1 — Concern | Debugs alone during an outage, proposes scaling to fix a design limit, or delays revoking a leaked credential |

Also note:
- **Ownership:** does the candidate own the outcome beyond their own code?
- **Precision:** do they name the metric, limit or setting that proves the cause?
- **Judgement:** in S-002, do they choose and defend an option, including its cost?

A strong Senior candidate leads S-008 and S-010 confidently and gives a numeric, defended answer to S-002.
