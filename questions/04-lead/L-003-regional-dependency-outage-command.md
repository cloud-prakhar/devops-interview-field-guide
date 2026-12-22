# L-003 · A regional AWS service is impaired and checkout is failing: do you fail over?

> “It's 09:40 on a Monday. AWS Health shows increased error rates for a service our order pipeline depends on in our primary Region, and 30% of checkouts are failing. We have a warm standby in a second Region that we've rehearsed twice. You're the incident commander. Walk me through the first hour and the decision to fail over or wait.”

**ID:** L-003 · **Band:** Lead · **Technology:** AWS · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You run the incident as a **commander**: roles, a cadence, one decision-maker, and an executive channel separate from the technical one.
- You decide with **pre-agreed criteria** (customer impact, time already elapsed against the recovery time objective, risk of the failover itself, and data-loss exposure), not with optimism about when AWS will recover.
- You know that **failover itself has risk**: data written in the last few minutes, the backlog in queues, and **control-plane dependencies** that may be impaired during the event. You fail over using data-plane mechanisms you have rehearsed.
- You also plan the **return**, and you write a review that improves the decision criteria, not only the technology.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First ten minutes: declare a major incident and set roles: me as commander, an operations lead for the primary Region, a second operations lead preparing the standby, a communications lead posting customer updates every 30 minutes, and a scribe. I'd open a separate executive channel so leaders get one summary instead of joining the technical call.

While we confirm the impact, operations tries cheap in-Region mitigations: shed non-critical work, raise retries with backoff on the affected calls, and turn off features that depend on the impaired service.

The failover decision uses criteria we agreed before the incident. Our runbook says: if checkout failures are above 10% for 30 minutes with no in-Region mitigation working, and AWS hasn't given a recovery signal, we fail over. Our rehearsed failover takes about 40 minutes and may lose up to 5 minutes of orders, which we can reconcile from the payment provider. At 10:10 we've met the criteria, so I make the call, say it out loud, and the scribe records it.

We fail over with what we rehearsed: routing controls or health-check-based DNS failover, which are data-plane operations, not by creating new resources or records during the event. Then we drain or replay the primary Region's queue backlog carefully once it recovers, and only return to the primary when it has been stable and we've reconciled data. Afterwards, the review asks whether the 30-minute trigger was right, not just what AWS broke.”

</details>

## How it works and why

**Incident structure at lead level.** The Google SRE book's chapter on managing incidents recommends declaring early, separating roles (incident command, operations, communication, planning), and keeping one clear owner of the overall state. At lead level two additions matter:
- **An executive channel.** Leaders get a short summary on a fixed cadence: impact, current action, next decision time. This keeps them off the technical bridge and stops parallel instructions.
- **Decision records.** Every major decision gets a time, an owner and its reasoning in the incident document. The post-incident review depends on it.

**Pre-agreed failover criteria.** Failing over is a trade-off, and the middle of an incident is the worst time to invent the rule. Good criteria include:
1. customer impact above a threshold for a set time;
2. in-Region mitigations tried and not enough;
3. no credible recovery signal from the provider;
4. failover risk acceptable: last successful rehearsal date, expected data loss within the recovery point objective (RPO), and the standby's capacity.

Compare the expected time to recover by waiting (unknown, possibly short) with the known time to fail over plus its risk. If you're 30 minutes into a 4-hour RTO and failover takes 40 minutes, waiting another 30 minutes still leaves margin. At 2 hours in, it doesn't.

**Why control planes matter during recovery.** AWS's Fault Isolation Boundaries whitepaper separates **control planes** (APIs that create, describe, update and delete resources) from **data planes** (the running service). Control planes are more complex and more likely to be impaired during an event. Its advice is to **remove control-plane dependencies from your recovery path**. Global services are a special case: most have their control plane in one Region while the data plane is distributed. For Route 53, the paper lists the control plane in us-east-1 and notes that since December 2025 there is a standby control-plane endpoint in us-west-2. A failover that depends on creating DNS records or launching capacity during the event is weaker than one that flips a pre-built switch. Two data-plane options:
- **Route 53 health checks and failover records**, created in advance; the health check result moves traffic.
- **Application Recovery Controller (ARC) routing controls**, whose clusters are a data plane of endpoints in five AWS Regions, so you can change routing even if one Region is impaired.

**Detecting provider events.** AWS Health shows events affecting your account in the AWS Health Dashboard, and you can route them to Amazon EventBridge so they page the on-call engineer with context. Treat it as one signal among your own metrics, not the trigger.

The diagram shows the decision. Amber is the in-Region mitigation, red is the criteria gate, blue is the failover path, and green is a stable state.

```mermaid
flowchart TD
  A["Detect: checkout failures 30%<br/>AWS Health event in primary Region"] -->|"Declare major incident, assign roles"| B["In-Region mitigations<br/>shed load, disable dependent features"]
  B -->|"Failures back under 10%"| S1["Stay in primary<br/>monitor, keep comms cadence"]
  B -->|"Still above 10%"| C{"Criteria met?<br/>30 min impact, no recovery signal,<br/>rehearsal under 90 days old, RPO OK"}
  C -->|"No"| B
  C -->|"Yes: commander decides, scribe records"| D["Fail over with ARC routing control<br/>or pre-built DNS failover"]
  D -->|"Verify standby: orders succeed"| S2["Serve from second Region"]
  S2 -->|"Primary stable 24 h, data reconciled"| E["Planned failback"]
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef gate fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef act fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,B warn
  class C gate
  class D,E act
  class S1,S2 ok
```

## Worked example

**Commander's log** (illustrative):

| Time | Entry |
| --- | --- |
| 09:40 | Alert: checkout error rate 30%; AWS Health shows elevated errors for a dependency in the primary Region. Major incident declared. Roles assigned. |
| 09:48 | Ops: retries with backoff raised; recommendations and email receipts disabled to cut load on the dependency. Error rate 22%. |
| 09:55 | Comms: first status page update (“some customers can't complete checkout; next update 10:25”). Exec summary posted. |
| 10:05 | Standby lead: second Region warm, scaled to 60% of peak, scaling to 100%. Last rehearsal 41 days ago. |
| 10:10 | Criteria met (above 10% for 30 min; no recovery estimate). **Decision: fail over.** Expected order loss ≤ 5 min, to be reconciled from the payment provider. |
| 10:12 | Routing control flipped to the second Region. |
| 10:31 | Checkout success 99.6% from the second Region. Status “mitigated”. |
| 14:30 | Primary stable since 12:50. Failback planned for 06:00 tomorrow, low-traffic window. |

**Flip a routing control** (rehearsed command; the ARNs and endpoint are placeholders. ARC gives you the cluster endpoints, and you should try them in turn):

```bash
aws route53-recovery-cluster update-routing-control-state \
  --routing-control-arn arn:aws:route53-recovery-control::123456789012:controlpanel/abc/routingcontrol/primary \
  --routing-control-state Off \
  --endpoint-url https://<cluster-endpoint-from-arc> --region <endpoint-region>
```

**Executive summary template** posted every 30 minutes:

> **Impact:** about 20% of checkouts failing since 09:40. **Cause:** AWS dependency impaired in our primary Region (AWS-acknowledged). **Action:** failing over to our second Region, decided at 10:10; ETA 10:50. **Risk:** up to 5 minutes of orders may need reconciliation. **Next update:** 10:40.

## What changes if…

**Follow-up:** “Ten minutes after you fail over, AWS posts that the primary Region has recovered. A director asks you to switch back immediately. What do you say?”

<details>
<summary>Worked answer</summary>

No, not immediately. Every switch is a risky change, and the primary has just recovered: early recovery can be partial, queues are backed up, and a quick return risks a second outage the same day. I'd keep serving from the second Region, which is now stable, and set conditions for failback: the primary stable for an agreed period, the backlog replayed or reconciled, data consistency checked, and a planned low-traffic window with the same rehearsed procedure. I'd explain this to the director as reducing the chance of a second customer-facing incident, with a clear time for the decision.

**Common mistake:** treating failover as the end of the incident. Data reconciliation, backlog handling and failback are where many teams cause their second outage.

</details>

## Practice and references

**Exercise:** Write the failover criteria for your own (or an imagined) service as a short table: trigger, threshold, duration, who decides, and what data loss is acceptable. Then run a 30-minute tabletop where a colleague plays AWS Health updates and executives, and record each decision with its time.

<details>
<summary>Answer key</summary>

A strong set of criteria is measurable (“checkout success below 90% for 30 minutes”), names one decision-maker and a deputy, states expected data loss and how it's reconciled, includes a freshness condition (“last successful rehearsal within 90 days, else the decision needs a director”), and defines failback conditions. In the tabletop, check: was the incident declared within 10 minutes? Was there a comms update on schedule? Was the decision recorded with reasons? Were mitigations tried in parallel with preparing the standby? Gaps found become action items with owners.

</details>

**References**

- Official: [AWS Fault Isolation Boundaries — global services](https://docs.aws.amazon.com/whitepapers/latest/aws-fault-isolation-boundaries/global-services.html) — Reading goal: list which global control planes live in one Region and why to remove them from recovery paths.
- Official: [Control planes and data planes](https://docs.aws.amazon.com/whitepapers/latest/aws-fault-isolation-boundaries/control-planes-and-data-planes.html) — Reading goal: learn to classify each step of your failover runbook.
- Official: [Routing control in ARC](https://docs.aws.amazon.com/r53recovery/latest/dg/routing-control.html) — Reading goal: understand clusters, routing controls and safety rules.
- Official: [Monitoring events in AWS Health with Amazon EventBridge](https://docs.aws.amazon.com/health/latest/ug/cloudwatch-events-health.html) — Reading goal: route provider events to your alerting with context.
- Study: [Google SRE book — Managing Incidents](https://sre.google/sre-book/managing-incidents/) — Reading goal: learn when to declare and how roles keep an incident under control.

**Related:** [L-001 second region decision](L-001-second-region-for-contractual-rto.md) · [S-002 capacity for zone loss](../03-senior/S-002-capacity-for-zone-loss.md) · [S-008 5xx after a deploy](../03-senior/S-008-5xx-after-deploy-behind-cloudfront.md)
