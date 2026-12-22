# L-029 · Self-service infrastructure or a ticket queue?

> “Our platform team of six handles every infrastructure request through tickets: new queues, buckets, databases, DNS records. Teams wait weeks, and the platform team is burning out. Some leaders want self-service; security worries it means chaos. You decide. What do you recommend and how do you prove it's working?”

**ID:** L-029 · **Band:** Lead · **Technology:** Terraform · **Style:** Decision · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Cost, Architecture, Security · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Diagnose the queue with numbers:** demand versus capacity, backlog, and lead time. A queue running above 100% utilisation grows without limit; no amount of effort fixes that.
- **Self-service with guardrails, not instead of guardrails:**
  - versioned modules;
  - the standard pipeline;
  - policy on every plan;
  - scoped identities;
  - so security improves, because every change is reviewed code.
- **Start small:** a minimum viable platform for the most common requests. Keep tickets for rare, risky or novel needs.
- **A cost case with sensitivity**, and an honest view that saved hours are reinvested, not money in the bank.
- **Measure outcomes:**
  - lead time;
  - share of requests self-served;
  - change failure rate;
  - platform team toil;
  - developer satisfaction.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd quantify the queue. Say 120 requests a week, about two and a half hours each, and six engineers with 35 hours each: capacity is around 84 a week. Demand is 143% of capacity, so the backlog grows every week. With 300 open tickets and 84 closed a week, Little's law gives a lead time of about three and a half weeks, and rising. Working harder doesn't fix a queue above 100%; changing the work does.

Most requests are repetitive: a queue, a bucket, a DNS record, a standard database. I'd turn the top request types into self-service. Each gets a versioned module with secure defaults, used from the team's own repository through the standard pipeline: plan, policy checks, review, apply with scoped OIDC roles. That answers security's worry. Every change is code, reviewed, policy-checked and auditable, which is more control than a ticket where an engineer clicks in a console.

I'd start with a minimum viable platform: the five most common request types, which might be 75% of volume. Tickets stay for unusual or high-risk requests: new network connectivity, cross-account trust, anything novel. The platform team's time moves from fulfilling tickets to building and supporting modules.

On cost: with those assumptions, the platform team's hours on requests drop from about 300 a week to about 100. The build pays back in roughly three months, and still in under five if only half the requests move. The saving doesn't appear as a lower bill. It becomes platform capacity for reliability work.

Success measures: request lead time from weeks to hours, share of requests self-served, change failure rate on self-served changes, toil hours, and a quarterly developer survey.”

</details>

## How it works and why

**Queue maths.**
- **Utilisation** = demand ÷ capacity. Above 100%, the backlog grows without limit. Near 100%, waits get very long ([L-020](L-020-consolidation-and-utilisation-targets.md) shows the same effect for servers).
- **Little's law:** average items in the system = throughput × average time in the system. So lead time ≈ backlog ÷ throughput. It turns “teams wait weeks” into a number you can track. Strictly, the law describes a stable system. For a queue that's growing, treat the result as today's estimate, knowing it will rise.

**What research says.** DORA's platform engineering capability describes platforms as shared toolchains and self-service “golden paths”. Its 2024 research found that developer independence, the ability to do tasks without relying on an enabling team, came with a 5% productivity improvement at team and individual level. It also warns that platforms can reduce throughput and change stability if not carefully managed, and recommends:
- a balanced scorecard;
- starting with a minimum viable platform for the most common workflow.

Its change approval research similarly finds that heavyweight external approvals, such as change advisory boards, are not an effective way to get stability.

**Self-service with guardrails.**

| Concern | How self-service handles it |
| --- | --- |
| “Teams will create insecure resources” | Modules with secure defaults ([P-026](../02-practitioner/P-026-terraform-module-design-and-versioning.md)); policy on every plan ([S-028](../03-senior/S-028-terraform-policy-as-code-tags-and-encryption.md)) |
| “No review” | Pull request plus CODEOWNERS; platform team reviews only module changes and exceptions |
| “Too much access” | Per-state OIDC roles with only the permissions the modules need ([L-025](L-025-infrastructure-as-code-operating-model.md)) |
| “Costs will explode” | Required tags, budgets per team, cost estimates in pull requests |
| “Teams can't run it” | Templates, docs, office hours; platform team is on call for the platform |

**What stays a ticket.** Rare, risky or novel requests: cross-account trust, new network connectivity, new data stores without a module, and exceptions to policy. Keep the ticket path, but make it the exception.

```mermaid
flowchart LR
  R["Infra request"] -->|"common type<br/>(~75%)"| S["Self-service:<br/>module + team repo PR"]
  R -->|"rare / risky / novel"| T["Ticket to platform team"]
  S -->|"plan + policy + review"| A["Apply via pipeline<br/>(scoped OIDC role)"]
  T -->|"repeated 3+ times"| M["Build a new module"]
  M -->|"adds to catalogue"| S
  classDef req fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ss fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef tk fill:#fef3c7,stroke:#d97706,color:#78350f
  class R req
  class S,A,M ss
  class T tk
```

The diagram shows the two paths. Common requests go self-service (green). Rare ones go to tickets (amber), and repeated ticket types feed new modules back into the self-service path.

## Worked example

**Queue versus self-service.** The script is real; every input is hypothetical, so replace them with your own ticket data.

```python
"""Compare a ticket queue with self-service modules. All inputs are hypothetical."""
requests_per_week = 120          # infra requests from 60 teams
platform_engineers = 6
hours_per_ticket = 2.5           # hands-on effort per request in the queue model
engineer_hours_per_week = 35
loaded_cost_per_hour = 95        # USD, hypothetical
self_service_share = 0.75        # share of requests a module + pipeline can serve
self_service_hours_each = 0.3    # platform support per self-served request
build_cost_hours = 2400          # one-off: modules, templates, docs (~6 people x 10 weeks)

capacity = platform_engineers * engineer_hours_per_week / hours_per_ticket   # tickets/week
util = requests_per_week / capacity
print(f"queue capacity {capacity:.0f}/week, utilisation {util:.0%}")
backlog = 300                     # tickets currently open (hypothetical)
throughput = min(requests_per_week, capacity)
print(f"Little's law: lead time = backlog / throughput = {backlog}/{throughput:.0f} = {backlog/throughput:.1f} weeks")

remaining_tickets = requests_per_week * (1 - self_service_share)
hours_ss = (remaining_tickets * hours_per_ticket
            + requests_per_week * self_service_share * self_service_hours_each)
hours_q = requests_per_week * hours_per_ticket
saved_hours = hours_q - hours_ss
print(f"platform hours/week: queue {hours_q:.0f} vs self-service {hours_ss:.0f} (saves {saved_hours:.0f})")
print(f"payback on build effort: {build_cost_hours/saved_hours:.1f} weeks; "
      f"annual saving ${saved_hours*52*loaded_cost_per_hour:,.0f} vs build ${build_cost_hours*loaded_cost_per_hour:,.0f}")
for share in (0.5, 0.75, 0.9):
    h = requests_per_week*(1-share)*hours_per_ticket + requests_per_week*share*self_service_hours_each
    print(f"  sensitivity: self-service share {share:.0%} -> {h:.0f} h/week, payback {build_cost_hours/(hours_q-h):.1f} weeks")
```

```text
queue capacity 84/week, utilisation 143%
Little's law: lead time = backlog / throughput = 300/84 = 3.6 weeks
platform hours/week: queue 300 vs self-service 102 (saves 198)
payback on build effort: 12.1 weeks; annual saving $978,120 vs build $228,000
  sensitivity: self-service share 50% -> 168 h/week, payback 18.2 weeks
  sensitivity: self-service share 75% -> 102 h/week, payback 12.1 weeks
  sensitivity: self-service share 90% -> 62 h/week, payback 10.1 weeks
```

**Reading it honestly.**
- **The queue can never catch up.** At 143% utilisation, about 36 new tickets a week are added to the backlog, so the 3.6-week lead time keeps rising.
- **The decision holds even with a weaker uptake.** At a 50% self-service share, payback is still about 18 weeks.
- **The “annual saving” is capacity, not cash.** The six engineers stay; their hours move to reliability and platform work. Present it that way to finance.

**Scorecard after launch** (targets to agree with leadership):

| Measure | Today | Target at 6 months |
| --- | --- | --- |
| Request lead time (common types) | 3.6 weeks and rising | < 1 day |
| Share self-served | 0% | ≥ 70% |
| Change failure rate, self-served changes | — | ≤ the ticket path's rate |
| Platform toil hours/week | ~300 | ≤ 120 |
| Developer satisfaction (quarterly survey) | Baseline | Improving |

## What changes if…

**Follow-up:** “Three months in, self-service adoption is only 30%. Teams say the modules are ‘harder than filing a ticket’. What do you do?”

<details>
<summary>Answer</summary>

Treat it as product feedback, because that's what it is.

1. **Watch people use it.** Sit with three teams doing a real request. Count the steps, the confusing errors and the waits, for example a slow pipeline or unclear policy messages.
2. **Fix the top friction:**
   - a one-command template (`new-queue orders-events`);
   - examples for the five most common cases;
   - policy messages that say how to fix the problem;
   - a plan summary posted in the pull request.
3. **Make the ticket path honest.** If tickets for standard resources still get fast, special treatment, people will keep using them. Answer standard-type tickets with a link and an offer to pair, not a manual fulfilment.
4. **Measure again** after each change. Set a target for the next quarter.

**Common mistake:** declaring self-service done when the modules exist. DORA's guidance is to treat the platform as a product with users. Adoption is earned through ease, not mandated by a policy memo.

</details>

## Practice and references

**Exercise:** Replace the inputs in `compare.py` with your own team's (or a plausible) ticket data. Then find the self-service share at which payback exceeds one year, and the platform team size at which the current queue would be stable (utilisation below 80%).

<details>
<summary>Answer key</summary>

**Payback longer than 52 weeks:** solve `build_cost_hours / (hours_q - h(share)) > 52` for `share`. With the example inputs, `hours_q - h = 120 × share × (2.5 − 0.3) = 264 × share`. Payback exceeds 52 weeks when `264 × share < 2400 / 52 ≈ 46.2`, so `share < about 17.5%`.

**Queue stable at 80% utilisation:** capacity must be at least `120 / 0.8 = 150` tickets a week, which is `150 × 2.5 / 35 ≈ 10.7`, so 11 engineers. Nearly double the team, just to keep the current manual process from growing.

Both numbers make the case clearer than opinions do.

No cost: it's a local script.

</details>

**References**

- Official: [DORA: Platform engineering](https://dora.dev/capabilities/platform-engineering/) — Reading goal: understand golden paths, developer independence and the advice to start with a minimum viable platform.
- Official: [DORA: Streamlining change approval](https://dora.dev/capabilities/streamlining-change-approval/) — Reading goal: see why heavyweight external approvals don't buy stability.
- Official: [Creating modules](https://developer.hashicorp.com/terraform/language/modules/develop) — Reading goal: design modules that raise the level of abstraction for self-service.
- Official: [HCP Terraform no-code provisioning](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/no-code-provisioning/provisioning) — Reading goal: compare a managed self-service option with a pipeline-based one.
- Study: [Little's law](https://en.wikipedia.org/wiki/Little%27s_law) — Reading goal: understand the law and its assumption of a stable (stationary) system.

**Related:** [L-025 IaC operating model](L-025-infrastructure-as-code-operating-model.md) · [P-026 module design](../02-practitioner/P-026-terraform-module-design-and-versioning.md) · [L-020 utilisation targets](L-020-consolidation-and-utilisation-targets.md)
