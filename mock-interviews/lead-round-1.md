# Lead mock interview · Round 1

A 55-minute round for candidates with 8–12 years of experience. It tests decision-making under pressure, financial judgement, governance design and organisational change.

[← Mock interviews](README.md) · [Home](../README.md) · [Lead questions](../questions/04-lead/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–14 min | [L-003 · A regional AWS service is impaired and checkout is failing](../questions/04-lead/L-003-regional-dependency-outage-command.md) | Incident |
| 14–27 min | [L-004 · How much should we commit to Savings Plans, and which kind?](../questions/04-lead/L-004-savings-plans-commitment-strategy.md) | Decision |
| 27–40 min | [L-009 · Design release governance on GitHub that proves separation of duties](../questions/04-lead/L-009-release-governance-separation-of-duties.md) | Architecture |
| 40–51 min | [L-002 · Move from one big AWS account to many](../questions/04-lead/L-002-single-account-to-multi-account.md) | Architecture |
| 51–55 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After L-003:** “Afterwards, the CEO asks why we didn't fail over at 09:45 instead of 10:10. How do you answer?”

<details>
<summary>Answer</summary>

Explain the trade-off with the facts available at each time. At 09:45 the in-Region mitigations were still in progress and had already cut errors from 30% to 22%; failing over has its own risk (up to five minutes of orders to reconcile, a 40-minute procedure). The pre-agreed criteria set a 30-minute threshold to avoid failing over for short events. Then be open to improving: if the review shows the threshold was too conservative for checkout, propose changing it, with the cost (more failovers for brief events). Show the decision record, not opinions.

</details>

**After L-004:** “The CFO says: ‘Just buy the three-year, all-upfront plan, it's the biggest discount.’ What do you say?”

<details>
<summary>Answer</summary>

The discount is only worth it if we use the commitment for all three years, and Savings Plans can't be cancelled. With planned migrations to containers and possibly another Region, the risk of idle commitment is real. Quantify it: show the saving if usage holds, and the loss if usage falls 15–20%. Propose a middle path: a three-year Compute Savings Plan sized at the floor that's very unlikely to fall, plus one-year tranches above it. All-upfront also ties up cash, which finance may value differently; that's their call, so give them the numbers.

</details>

**After L-009:** “An engineer says the environment approval is rubber-stamped: approvers click approve in seconds. Is the control still effective?”

<details>
<summary>Answer</summary>

Partly. Separation of duties still holds, since no one deploys their own change alone, but the review adds little if approvers don't look. Improve the signal: show the approver what matters (the diff summary, test and scan results, the change ticket), reserve required approvals for risky changes, and let low-risk changes flow with automated checks only. Measure it: time-to-approve distributions and post-incident reviews that ask whether approval could have caught the problem. A control that people bypass mentally is a design problem, not a discipline problem.

</details>

**After L-002:** “Halfway through, the CTO wants to pause the migration to free engineers for a product launch. How do you respond?”

<details>
<summary>Answer</summary>

Make the pause explicit and safe rather than resisting it. The phased plan helps: the foundation (organization, guardrails, logging, Identity Center) is already protecting the legacy account, so pausing workload moves doesn't undo that. Agree to keep two things running: new services still land in new accounts (the default path costs no extra effort), and in-flight migrations are finished or rolled back, never left half done. Set a restart date and record the risk carried during the pause with an owner.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Frames the decision and its criteria, quantifies options including the cost of being wrong, names owners, and plans communication with executives and teams |
| 2 — Acceptable | Sound technical answer but thin on organisational mechanics (owners, cadence, reporting) |
| 1 — Concern | Decides by authority or optimism, ignores financial or people impact, or proposes a big-bang change |

Also note:
- **Influence:** does the candidate bring finance, legal and product into decisions rather than deciding for them?
- **Reversibility:** do they prefer staged, reversible moves and say what would make them change course?
- **Measurement:** do they define how leadership will know it worked?

A strong Lead candidate makes clear, recorded decisions in L-003 and L-004 and designs mechanisms, not one-off fixes, in L-009 and L-002.
