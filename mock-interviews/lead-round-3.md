# Lead mock interview · Round 3

A 55-minute round for staff, principal and lead candidates. It's all containers at company scale: which applications to migrate, a critical vulnerability, a growing bill and a delivery platform that stands up to an audit.

[← Mock interviews](README.md) · [Home](../README.md) · [Lead questions](../questions/04-lead/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–13 min | [L-051 · Containerise 180 legacy applications: which ones, in what order, and which never?](../questions/04-lead/L-051-docker-legacy-application-migration.md) | Decision |
| 13–26 min | [L-053 · A critical vulnerability is in hundreds of images: lead the response](../questions/04-lead/L-053-docker-critical-vulnerability-across-images.md) | Incident |
| 26–39 min | [L-054 · Container builds and registries cost more every month: decide what to fix](../questions/04-lead/L-054-docker-build-registry-storage-cost.md) | Decision |
| 39–52 min | [L-055 · Design a container delivery platform for 500 engineers](../questions/04-lead/L-055-docker-container-delivery-platform.md) | Architecture |
| 52–55 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After L-051:** “In month nine, the finance director points out that infrastructure costs have *risen* 15% since the programme began, and asks why it shouldn't be stopped. What do you say?”

<details>
<summary>Answer</summary>

Confirm it openly: we're paying for two platforms, and savings come only when old servers are switched off.
- **Show the split:** old platform, new platform and one-off project cost, with the number of servers actually off.
- **Say if that's planned.** If the plan showed this peak, compare with it. If it didn't, say so and correct the forecast.
- **Offer options:** finish the applications already in progress and switch off their servers; continue as planned; or stop, and name what's then paid for permanently. Two half-finished platforms are the most expensive result.
- **Recommend** finishing what's started before beginning a new wave, with a limit on applications running in both places.

</details>

**After L-053:** “A large customer asks in writing: ‘Are you affected?’ Your legal team wants to say nothing until everything is fixed. You're still missing data for six services. What do you recommend?”

<details>
<summary>Answer</summary>

Recommend a short, accurate statement, approved by legal and security. Silence often breaks a contract's notification terms, and customers will assume the worst.
- **Say what's known:** when we started, that internet-facing services are mitigated, and that the investigation continues.
- **Say what isn't known,** and when the next update comes. Don't write “not affected” while six services are unknown.
- **Leave out** details that would help an attacker, such as product versions.
- **One voice:** the same text for all customers, with one contact.
- Legal decides on notification duties. My part is to give them correct facts and the time pressure, and not to answer around them.

</details>

**After L-054:** “After you introduce the shared build cache, a release contains code from someone's unmerged branch. The team wants caching switched off everywhere. How do you respond?”

<details>
<summary>Answer</summary>

Treat it as a security incident first: which releases used that cache, and what do they contain? Roll back, clear the cache, and rebuild those releases without it.
- **Likely design error:** pull-request builds could *write* to the cache that release builds *read*.
- **Fix:** only builds from protected branches write the release cache. Pull requests may read it, and write to their own.
- **For the most critical services,** build releases without a shared cache, and accept the longer time.
- **Check regularly:** a scheduled clean build whose result is compared with the cached one.
- Turning it off everywhere would bring back the cost and the waiting, without fixing the trust boundary. But I'd pause it until the write rules have changed.

</details>

**After L-055:** “The company buys a startup with 30 services and its own pipeline. An executive asks you to exempt them from signature verification ‘until things settle down’. Do you agree?”

<details>
<summary>Answer</summary>

Yes to time, no to an open-ended exemption.
- **Keep it separate:** they run in their own clusters or accounts, so the exemption doesn't weaken verification for everyone else.
- **Report only from day one,** so we can see the gap without stopping them.
- **Quick minimum controls:** their registry is mirrored, their images are scanned, their push credentials are inventoried, and a named person owns the risk.
- **An end date with steps,** for example internet-facing services in 60 days and the rest in 120. The executive signs the risk, and sees the progress monthly.
- **Tell the auditors** about the scope and the plan before they find it.
- And look at their pipeline with an open mind. If parts are better, adopt them.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Turns goals into decisions with owners, dates and numbers; protects running services; says clearly what isn't known; keeps guardrails while making the right path the easy one |
| 2 — Acceptable | Technically sound, but weak on ownership, cost or communication |
| 1 — Concern | Promises a date or a “not affected” without evidence, deletes by age alone, or grants exceptions with no end |

Also note:
- **Outcomes:** does the candidate measure servers switched off and fix-to-production time, rather than activity?
- **Evidence:** do they separate “not found” from “not affected”, and “signed” from “safe”?
- **Influence:** do they give teams a reason to join, instead of only a rule?

A strong Lead candidate can tell a finance director, an auditor and an application team the same truth, each in terms they can act on.
