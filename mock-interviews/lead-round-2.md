# Lead mock interview · Round 2

A 55-minute round for staff, principal and lead candidates. It mixes leading a control-plane incident, a fleet-wide operating-model decision, a cloud commitment decision with finance, and a Well-Architected review for a regulated platform.

[← Mock interviews](README.md) · [Home](../README.md) · [Lead questions](../questions/04-lead/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–13 min | [L-036 · A new controller is overloading the Kubernetes API server: lead the incident](../questions/04-lead/L-036-kubernetes-api-server-overload-from-controller.md) | Incident |
| 13–26 min | [L-040 · Keep pushing config with Ansible, or move to immutable images?](../questions/04-lead/L-040-ansible-push-config-versus-immutable-images.md) | Decision |
| 26–39 min | [L-047 · BigQuery editions or on-demand: choosing the organisation's pricing model](../questions/04-lead/L-047-google-cloud-bigquery-editions-versus-on-demand.md) | Decision |
| 39–52 min | [L-050 · Google Cloud Well-Architected review of a two-region GKE and Spanner platform](../questions/04-lead/L-050-google-cloud-well-architected-review-gke-spanner-platform.md) | Architecture |
| 52–55 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After L-036:** “The team that owns the controller says the incident review is blaming them, and their director asks you to drop the ‘controller admission standard’ action. How do you respond?”

<details>
<summary>Answer</summary>

Keep the action, and change how it's framed:
- **Blameless means the system is the cause.** Here the system allowed any team to run a controller on a shared control plane without review, guardrails or limits. The standard fixes that system, for every team, not just this one.
- **Co-own it:** invite the controller team to help write the standard, since they now know the failure mode best. Their experience becomes the checklist: informers instead of polling, pagination, backoff on 429.
- **Make it cheap to comply:** a template or library with the right client behaviour, and a short review path, so the standard speeds teams up rather than blocking them.
- **Escalate only if needed:** if the director still objects, the decision goes to whoever owns shared-platform risk, with the incident's impact stated plainly.

</details>

**After L-040:** “Six months into the migration, the immutable image pipeline is the new bottleneck: patching takes longer than before because every fix needs a full rebuild and rollout. What do you do?”

<details>
<summary>Answer</summary>

Treat it as a pipeline problem to measure and fix, not a reason to go back:
- **Measure where the time goes:** build, test, image distribution, rollout. Usually one stage dominates.
- **Typical fixes:**
  - layered images, so a patch rebuilds only the top layers;
  - parallel and cached builds;
  - automated tests that gate the image instead of manual sign-off;
  - faster replacement (larger rollout batches with health checks), within the error budget.
- **Set a target,** for example critical patches in production within N days, and report against it.
- **Allow a documented emergency path** for a critical vulnerability, such as an in-place patch followed by a rebuild, so the urgent case doesn't drive the whole design.

</details>

**After L-047:** “A year later, usage has dropped by 40% after a big optimisation project, but you're locked into a commitment. How do you handle it with finance?”

<details>
<summary>Answer</summary>

Own it early and turn it into a plan:
- **Tell finance as soon as the trend is clear,** with numbers: the committed slots, current use, and the monthly cost of the idle part.
- **Use the capacity:** move other steady workloads (other folders still on on-demand) onto the reservation, so committed slots replace on-demand spend elsewhere.
- **Present the trade-off honestly:** the optimisation saved more than the idle commitment costs. Show the net saving, not just the waste.
- **Fix the process for renewal:** size the next commitment to the new floor, and make sure future optimisation programmes are coordinated with commitment renewals.

</details>

**After L-050:** “The board asks: ‘Can't we just rely on Google's automatic failover? Why do we need people involved at 3 a.m.?’ What do you answer?”

<details>
<summary>Answer</summary>

Answer in terms of their own target:
- **The documented automatic failover for this configuration can take up to 45 minutes,** because Google confirms a full regional disruption before acting. Their target is 15 minutes.
- **A manual failover usually completes within a minute,** so people are what make 15 minutes achievable.
- **The choice is theirs:**
  - keep 15 minutes and fund on-call, alerting, a runbook and drills;
  - or accept up to about 45 minutes and rely on automation.

  Both are legitimate; mixing the target of one with the cost of the other isn't.
- **Either way, data loss isn't the issue:** the configuration's RPO is zero. The question is only how long the outage lasts.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Restores service first, then leads through structure and people; frames decisions as options with costs for the decision owner; keeps blameless culture while holding the line on systemic fixes |
| 2 — Acceptable | Sound technical answers, but decisions are made for the business rather than with it, or the people side is thin |
| 1 — Concern | Drops a systemic action under pressure, hides a costly commitment, or promises a target the design can't meet |

Also note:
- **Influence:** does the candidate bring other teams along rather than imposing?
- **Financial literacy:** are commitments, idle capacity and net savings explained clearly?
- **Clarity with executives:** can they explain an RTO trade-off in two sentences?

A strong Lead candidate turns each technical question into a decision someone accountable can make, with the evidence and costs in front of them.
