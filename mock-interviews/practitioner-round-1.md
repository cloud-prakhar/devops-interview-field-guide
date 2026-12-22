# Practitioner mock interview · Round 1

A 45-minute round for candidates with 3–5 years of experience. It leans on incidents and hands-on diagnosis, with one design and one decision question.

[← Mock interviews](README.md) · [Home](../README.md) · [Practitioner questions](../questions/02-practitioner/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–11 min | [P-002 · “Too many clients” during a traffic spike](../questions/02-practitioner/P-002-rds-connection-exhaustion.md) | Incident |
| 11–22 min | [P-008 · Design and review an SQS + Lambda order pipeline](../questions/02-practitioner/P-008-sqs-lambda-order-pipeline-review.md) | Architecture |
| 22–32 min | [P-004 · NAT gateway or VPC endpoints for AWS traffic?](../questions/02-practitioner/P-004-nat-gateway-versus-vpc-endpoints.md) | Decision |
| 32–42 min | [P-010 · Recover commits after a bad rebase and force-push](../questions/02-practitioner/P-010-recover-after-a-bad-force-push.md) | Incident |
| 42–45 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After P-002:** “You added RDS Proxy and the errors stopped. A week later, p99 latency for some queries doubled. What could the proxy have changed?”

<details>
<summary>Answer</summary>

Look for **connection pinning**. When a session does something the proxy can't safely share, such as setting session variables or using certain prepared-statement patterns, the proxy pins that client to one database connection, which reduces multiplexing and can bring back queueing. Check the proxy's pinning metrics and logs, find the statements that cause it, and change the application (for example, avoid per-session settings). Also check that the proxy's maximum connections setting leaves enough headroom for the busiest period.

</details>

**After P-008:** “The payment provider times out after 30 seconds but sometimes still charges the card. How does your design avoid a double charge on retry?”

<details>
<summary>Answer</summary>

Use an **idempotency key** per order, sent to the provider on every attempt, so the provider returns the original result instead of charging again. Record the order state in DynamoDB with a conditional write, such as `CHARGING` before the call and `CHARGED` after, so a retry sees the state and doesn't start a fresh charge. Set the SQS visibility timeout well above the function timeout, so a message isn't redelivered while the first attempt is still running.

</details>

**After P-004:** “Security asks that the batch jobs read only from our own S3 buckets. Where do you enforce that, now that traffic uses a gateway endpoint?”

<details>
<summary>Answer</summary>

Use an **endpoint policy** on the S3 gateway endpoint that allows access only to your buckets (or only to buckets in your organization, using a condition on the resource account or organization). Then traffic through that endpoint can't reach other buckets. Pair it with bucket policies on your buckets that require access through the endpoint (`aws:SourceVpce`) for sensitive data. Remember the endpoint policy limits the path; IAM policies still decide what each role can do.

</details>

**After P-010:** “How would you stop this happening again without banning rebase?”

<details>
<summary>Answer</summary>

Protect shared branches. Block force pushes on them with a ruleset or branch protection, and keep rebasing to personal branches. When someone must rewrite a shared branch, use `git push --force-with-lease`. It refuses if the remote has moved since your last fetch, which is exactly the case that lost the teammate's commits. Agree on the team convention in the contributing guide.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Forms a hypothesis from the symptoms, confirms it with a specific metric, log or command, fixes the cause (not just the symptom), and adds a guardrail |
| 2 — Acceptable | Correct fix, but weak on evidence or prevention |
| 1 — Concern | Treats symptoms (restart, scale up) without understanding, or proposes changes that add risk |

Also note:
- **Trade-offs:** in P-004 and P-008, does the candidate weigh cost, reliability and effort explicitly?
- **Numbers:** do they estimate (connections per instance, cost per GB) rather than speak in generalities?
- **Collaboration:** in P-010, do they communicate with the affected teammate before rewriting anything?

A strong Practitioner candidate scores 3 on at least two incidents and shows quantified trade-offs in the decision question.
