# S-002 · How much capacity do you need to survive losing a zone?

> “Our web tier peaks at 9,000 requests a second across three Availability Zones. If we lose a zone at peak, we must stay inside our latency target. How many instances do you run, and what does that resilience cost us?”

**ID:** S-002 · **Band:** Senior · **Technology:** AWS · **Style:** Decision · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Performance, Cost · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You derive per-instance capacity from **measurement** (a load test against the latency target), then size so the **surviving zones** carry peak load. This is called *static stability*: you don't depend on launching instances during the failure.
- You compare options with numbers: over-provision across 3 zones, spread across 4 zones, or rely on Auto Scaling plus load shedding. You show the **cost difference** and the **reliability risk** of each.
- You cover the mechanisms around it: cross-zone load balancing, **zonal shift** for gray failures, Auto Scaling rebalancing after recovery, and the dependencies (database, NAT, caches) that also need zone-loss capacity.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd measure what one instance can do. Say a load test shows our instance type stays inside the p99 latency target up to 400 requests a second, and I don't want to run hotter than 85% of that during a failure. That gives 340 per instance.

If a zone dies, two zones must carry 9,000, so I need 9,000 ÷ 340 ≈ 27 instances across those two zones. That's 14 per zone. With three zones that's 42 instances running all the time. Normal peak only needs about 30, so I'm paying roughly 40% extra for static stability.

The alternatives:
- Spread across four zones where the Region has them: losing one leaves three, so I need 9 per zone, 36 total, about 20% extra.
- Run 30 and let Auto Scaling replace capacity after the loss. That's cheapest, but for the five to ten minutes it takes, the survivors run at around 130% of safe load. We'd shed load and burn error budget, and we'd be depending on launching instances during a regional event.

For a checkout path with a 99.95% service level objective (SLO), I'd pay for static stability, possibly with four zones. Then I'd check that the database, NAT (network address translation) gateways and caches survive a zone loss too, and rehearse with an Application Recovery Controller (ARC) zonal shift.”

</details>

## How it works and why

**Step 1: capacity per instance from evidence.** Run a load test against one instance (or a small group) with production-like traffic. Find the request rate where p99 latency crosses the service level objective (SLO). In this example, that knee is 400 req/s. During a failure you still want headroom for retries, cache misses and uneven balancing, so set a failure-mode ceiling of 85%: **340 req/s per instance**.

**Step 2: static stability.** A statically stable design keeps working through a failure *without* needing to make changes, such as launching instances or reconfiguring. This matters because during a large event, launches may be slow, capacity may be scarce in the surviving zones, and control-plane operations are the very thing that may be impaired. AWS's disaster-recovery guidance makes the same data-plane versus control-plane point.

**Step 3: the options, quantified.** Peak load is 9,000 req/s. Instance price is **hypothetical** at USD 0.20/hour (730 h ≈ USD 146/month).

| Option | Instances running | Per-instance load at peak, normal | After losing one zone | Monthly cost (hypothetical) | Risk |
| --- | --- | --- | --- | --- | --- |
| A. No zone-loss headroom: 3 AZ × 10 | 30 | 300 req/s | 20 instances → **450 req/s (> 400 knee)** | 4,380 | SLO breach until scale-out completes |
| B. Static stability, 3 AZ × 14 | 42 | 214 req/s | 28 → **321 req/s** ✅ | 6,132 | None from capacity; +40% cost |
| C. Static stability, 4 AZ × 9 | 36 | 250 req/s | 27 → **333 req/s** ✅ | 5,256 | Needs 4 usable AZs, and dependencies in all 4 |
| D. 3 AZ × 12 + load shedding | 36 | 250 req/s | 24 → **375 req/s** (above the 340 ceiling, under the knee) | 5,256 | Thin margin; relies on shedding low-priority traffic |

**Quantifying option A's risk.** If a zone fails at peak, survivors see 450 req/s against a 400 knee, about 12% overload. Assume scale-out restores capacity in ~8 minutes, and assume overload causes ~15% of requests to fail or time out during that window. That costs ≈ 8 min × 15% = **1.2 “bad minutes”** of the 21.9-minute monthly budget for a 99.95% SLO. One event is survivable. But the assumption that scale-out succeeds within 8 minutes during a regional problem is exactly the risky part, and failures are rarely at your average peak.

**Step 4: the mechanisms around it.**
- **Cross-zone load balancing.** AWS documents it as always enabled at the ALB level, so the ALB spreads requests across all healthy targets regardless of zone.
- **Gray failures.** A zone that is *degraded*, not down, still passes health checks but is slow. Amazon Application Recovery Controller (ARC) **zonal shift** moves load-balancer traffic away from one zone on demand. **Zonal autoshift** lets AWS do it for you, and requires regular practice runs, which double as your rehearsal.
- **Recovery.** When the zone returns, Auto Scaling rebalances instances across zones. Make sure your minimum and desired values keep the per-zone count you sized for.
- **Dependencies.** Static stability is only as good as the weakest tier. Check RDS or Aurora Multi-AZ failover, NAT per zone (or regional NAT), cache clusters with replicas in other zones, and quotas in the surviving zones.

Read the diagram top to bottom. Green is normal operation across three zones, red is the lost zone, and amber is the surviving capacity that must absorb its share.

```mermaid
flowchart TD
  LB["ALB, cross-zone enabled<br/>9,000 req/s at peak"] -->|"3,000 req/s"| A["Zone a: 14 instances<br/>214 req/s each"]
  LB -->|"3,000 req/s"| B["Zone b: 14 instances<br/>214 req/s each"]
  LB -.->|"Zone lost or zonal shift"| C["Zone c: 14 instances"]
  A -->|"After loss: 4,500 req/s"| A2["Zone a: 321 req/s each<br/>under 340 ceiling"]
  B -->|"After loss: 4,500 req/s"| B2["Zone b: 321 req/s each<br/>under 340 ceiling"]
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef lost fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef absorb fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef lb fill:#dbeafe,stroke:#2563eb,color:#172554
  class LB lb
  class A,B ok
  class C lost
  class A2,B2 absorb
```

## Worked example

**Sizing formula** (keep it in the capacity plan):

```text
instances_per_zone = ceil( peak_rps / ((zones - 1) * per_instance_ceiling_rps) )
                   = ceil( 9000 / (2 * 340) ) = ceil(13.24) = 14     # 3 zones
                   = ceil( 9000 / (3 * 340) ) = ceil(8.82)  = 9      # 4 zones
```

**Rehearse it with a zonal shift** (AWS CLI v2; the load balancer ARN is a placeholder). Start in a staging environment with production-like load, with abort criteria agreed in advance:

```bash
aws arc-zonal-shift start-zonal-shift \
  --resource-identifier arn:aws:elasticloadbalancing:eu-west-1:123456789012:loadbalancer/app/web/0123456789abcdef \
  --away-from euw1-az3 --expires-in 30m --comment "S-002 zone-loss rehearsal"
# watch: per-target RequestCountPerTarget, TargetResponseTime p99, CPU on remaining zones
aws arc-zonal-shift list-zonal-shifts --status ACTIVE
```

**Illustrative rehearsal record:**

| Measure | Expected | Observed |
| --- | --- | --- |
| Requests per instance in surviving zones | ≈ 321 req/s | 330 req/s (slight imbalance) |
| p99 latency | ≤ 250 ms (SLO) | 238 ms |
| Error rate | < 0.1% | 0.04% |
| Database CPU | < 70% | 61% |

**What can go wrong:** the zone ID versus zone name trap. `euw1-az3` is a *zone ID*, which is consistent across accounts, while names like `eu-west-1c` map differently per account. Use zone IDs in runbooks. Also, if the shift reveals that one zone holds a shared dependency, such as the only cache primary, fix that before trusting the sizing.

## What changes if…

**Follow-up:** “Finance pushes back on the 40%. What's your most defensible middle ground?”

<details>
<summary>Worked answer</summary>

Separate traffic by criticality. Keep static stability for checkout and login, the revenue path, and accept reactive scaling plus load shedding for browsing and recommendations. If the critical path is ~30% of traffic, statically stable capacity for 2,700 req/s needs ceil(2,700 / (2 × 340)) = 4 instances per zone in a dedicated target group. The rest runs at normal sizing with a shedding rule (serve cached pages, disable recommendations) when per-instance load passes 340. The premium drops to roughly 10–15%. Other levers: Savings Plans or Reserved Instances on the always-on baseline (it's steady, so commitments fit well), smaller or Graviton instance types after testing, and four zones where available.

**Common mistake:** counting on “Auto Scaling will handle it” without measuring how long launches take under stress, or whether the surviving zones have capacity and quota. Reactive scaling is a valid choice only if you have quantified the window and accepted its error-budget cost explicitly.

</details>

## Practice and references

**Exercise:** Peak is 12,000 req/s, the per-instance failure ceiling is 300 req/s, and the Region offers 3 zones. Compute instances per zone for static stability, the total, and the premium over sizing for normal peak at 300 req/s per instance with no zone-loss headroom.

<details>
<summary>Answer key</summary>

Per zone = ceil(12,000 / (2 × 300)) = ceil(20) = **20**, so **60** total. Normal-peak sizing = 12,000 / 300 = 40 instances (≈ 14 per zone, 42 to keep zones even). Premium ≈ 60 / 42 − 1 ≈ **43%**. With 4 zones: ceil(12,000 / (3 × 300)) = 14 per zone = 56 total, about a 33% premium over 42.

</details>

**References**

- Official: [How Elastic Load Balancing works — cross-zone load balancing](https://docs.aws.amazon.com/elasticloadbalancing/latest/userguide/how-elastic-load-balancing-works.html) — Reading goal: confirm that ALBs always load-balance across zones at the load balancer level.
- Official: [Zonal shift in ARC](https://docs.aws.amazon.com/r53recovery/latest/dg/arc-zonal-shift.html) — Reading goal: learn how to move traffic away from an impaired zone and which resources are supported.
- Official: [Zonal autoshift in ARC](https://docs.aws.amazon.com/r53recovery/latest/dg/arc-zonal-autoshift.html) — Reading goal: understand practice runs and why they're required.
- Study: [Disaster recovery options in the cloud — data plane versus control plane](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html) — Reading goal: connect static stability to avoiding control-plane dependencies during recovery.

**Related:** [S-001 hung process detection and replacement](S-001-hung-process-health-checks.md) · [L-001 second region decision](../04-lead/L-001-second-region-for-contractual-rto.md)
