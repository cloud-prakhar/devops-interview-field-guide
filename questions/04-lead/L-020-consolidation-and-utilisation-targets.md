# L-020 · Set utilisation targets before consolidating a Linux fleet

> “Finance sees our EC2 fleet averaging 18% CPU and wants us at 60% by next quarter through consolidation. Engineering says higher utilisation will hurt latency. You own the decision. What target do you set, how do you get there, and how do you keep it from breaking things?”

**ID:** L-020 · **Band:** Lead · **Technology:** Linux · **Style:** Decision · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Cost, Performance · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You reject **one average number** as the target. Targets are set **per workload class**, at a **peak percentile**, with headroom for losing an Availability Zone (AZ).
- You know **latency climbs steeply as utilisation approaches 100%**, and that bigger pools of workers tolerate higher utilisation than small ones.
- You count **memory, network and disk**, not just CPU. You also watch for contention signals: steal time, pressure stall information (PSI) and throttling.
- You have a **safe path**:
  1. rightsize the obvious waste;
  2. co-locate with isolation;
  3. move in waves, guarded by latency service level objectives (SLOs);
  4. be ready to roll back.
- You put the savings in money and agree the trade-off with finance. You don't just argue.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd agree there's waste at 18%, but not to a 60% fleet average. An average hides peaks, and the latency cost of utilisation isn't linear.

I'd set targets by class:
- **Latency-sensitive services:** a **peak** (p99 of 5-minute samples) CPU target around 50%. With three AZs, losing one pushes the other two to about 75%, which is still below where queueing delay explodes.
- **Batch and asynchronous workers:** 70–80% or higher, because queueing there only delays work.
- **Memory-bound services:** sized on memory with headroom. CPU is irrelevant for them.

Then a staged plan:
1. **Rightsize first.** Use Compute Optimizer with the CloudWatch agent publishing memory, and a 32-day lookback if we have monthly cycles. Most savings come from oversized instances.
2. **Co-locate compatible workloads** on fewer, larger hosts, or on Kubernetes, with cgroup isolation: `cpu.weight` for priority, `memory.min` to protect critical services, and no tight CPU quotas on latency services.
3. **Move in waves,** with p99 latency, steal time and PSI as guardrails, and automatic rollback if the SLO burn rate rises.

I'd report savings in dollars per month alongside the SLO results, so finance sees both sides of the trade.”

</details>

## How it works and why

**Why averages mislead.** A fleet at 18% average might have services at 70% at peak and others at 2% all day. Raising the average by packing work onto the busy ones hurts. Raising it by shrinking the idle ones is free money. Set targets on a **high percentile of short-interval samples**. Compute Optimizer does the same: its default CPU threshold is P99.5, meaning it ignores only the top 0.5% of data points, and it adds headroom on top.

**Queueing: why latency explodes near 100%.** When requests arrive randomly, the time spent waiting grows sharply as utilisation approaches 1. For a single worker with random arrivals and service times, average response time is service time ÷ (1 − utilisation): twice the service time at 50%, ten times at 90%. A pool of many workers serving one queue tolerates much higher utilisation, because an idle worker is almost always available. The worked example shows both, from a real simulation.

**AZ-failure headroom.** If you run across three AZs and must survive losing one, the remaining two carry 1.5× their normal load. A normal peak of 50% becomes 75% during the failure. That's why “60% average” can be unsafe for a latency service, while 50% peak is an honest target.

**Not just CPU.** Consolidation also fails on:
- memory: OOM kills, or reclaim stalls visible in PSI ([S-020](../03-senior/S-020-memory-pressure-page-cache-and-psi.md));
- network bandwidth and packets per second;
- Elastic Block Store (EBS) throughput limits.

On EC2, memory isn't a default metric. Compute Optimizer reads `mem_used_percent` from the CloudWatch agent to include memory in its recommendations.

**Contention signals after consolidation.**

| Signal | Where | What it means |
| --- | --- | --- |
| Steal time (`st` in `top`, `steal` in `/proc/stat`) | Guest OS | Time stolen by the hypervisor, mainly on burstable or oversubscribed hosts |
| CPU pressure (`/proc/pressure/cpu`) | Guest or cgroup | Tasks waiting for CPU |
| `nr_throttled` in `cpu.stat` | cgroup | CPU quota hit ([S-017](../03-senior/S-017-p99-latency-spikes-from-cpu-throttling.md)) |
| p99 latency and error budget burn | Service SLO | What users feel |

**Isolation when co-locating** (cgroup v2):
- `cpu.weight` shares CPU in proportion when it is contended (default 100, range 1–10000), and doesn't cap usage when the CPU is free.
- `memory.min` is hard memory protection.
- `memory.high` throttles a cgroup that goes over it, applying reclaim pressure before an OOM kill.

Prefer weights over tight quotas for latency services.

**Decision options.**

| Option | Savings potential | Risk | Use for |
| --- | --- | --- | --- |
| Rightsize instances | High for idle or oversized | Low with headroom presets | Everything first |
| Co-locate on larger hosts or Kubernetes | Medium to high | Noisy neighbours; needs isolation | Many small services |
| Scale-to-zero or schedules | High for non-production | Cold start | Dev and test, batch |
| Raise targets uniformly | Looks high | Latency, AZ-failure risk | Never as a blanket rule |

## Worked example

**Real simulation** of a queue with Poisson arrivals and exponential service times averaging 10 ms. It ran locally with Python 3 using the script below (seed 42, 200,000 requests per row).

```text
 util workers  p50 ms  p99 ms
 0.50       1    13.9    92.9
 0.70       1    23.2   153.5
 0.80       1    34.8   220.5
 0.90       1    71.1   446.8
 0.95       1   138.9   943.8
 0.50       8     7.1    46.4
 0.70       8     8.2    48.0
 0.80       8     9.9    51.3
 0.90       8    15.1    70.9
 0.95       8    24.3   124.9
```

Reading it:
- **One worker:**
  - going from 50% to 90% utilisation multiplies p99 latency by almost five;
  - the 50% row matches theory (median 20 ms × ln 2 ≈ 13.9 ms).
- **Eight workers on one queue:**
  - 80% costs only about 10% more p99 than 50%;
  - p99 still nearly doubles by 90% and climbs steeply beyond.

The lesson: a service with many workers per host behind good load balancing can run hotter than a single-threaded one. No service should be planned near 90% at peak.

```python
"""Simulate a FIFO queue with c workers: Poisson arrivals, exponential service (mean 10 ms).
Prints p50 and p99 response time (wait + service) at several utilisation levels."""
import heapq, random

def simulate(util, workers, n=200_000, service_ms=10.0, seed=42):
    rng = random.Random(seed)
    rate = util * workers / service_ms          # arrivals per ms
    free = [0.0] * workers                      # time each worker becomes free
    heapq.heapify(free)
    t, out = 0.0, []
    for _ in range(n):
        t += rng.expovariate(rate)
        start = max(t, heapq.heappop(free))
        done = start + rng.expovariate(1 / service_ms)
        heapq.heappush(free, done)
        out.append(done - t)
    out.sort()
    return out[n // 2], out[int(n * 0.99)]

print(f"{'util':>5} {'workers':>7} {'p50 ms':>7} {'p99 ms':>7}")
for workers in (1, 8):
    for util in (0.5, 0.7, 0.8, 0.9, 0.95):
        p50, p99 = simulate(util, workers)
        print(f"{util:>5.2f} {workers:>7} {p50:>7.1f} {p99:>7.1f}")
```

**The savings conversation.** Hypothetical prices and fleet, for illustration only:

| Change | Instances before → after | Hypothetical monthly cost |
| --- | --- | --- |
| Rightsize 120 idle or oversized instances one size down | 120 × $140 → 120 × $70 | $16,800 → $8,400 |
| Consolidate 60 small services onto 12 larger hosts | 60 × $70 → 12 × $280 | $4,200 → $3,360 |
| Schedule non-production off nights and weekends (about 65% of hours) | 80 × $70 | $5,600 → $1,960 |
| **Total** | | **$26,600 → $13,720 (about 48% lower)** |

Most of the saving needs no increase in peak utilisation of latency services at all. That's the message to finance.

## What changes if…

**Follow-up:** “After the first consolidation wave, p99 latency on one service rose 30% while its CPU looked fine at 45%. What do you check?”

<details>
<summary>Answer</summary>

Look for contention the CPU average hides:
1. **CPU pressure and run-queue waits.** Check `/proc/pressure/cpu` and the service cgroup's `cpu.pressure`.
2. **Throttling.** Check `nr_throttled` in `cpu.stat`, in case it landed in a pod or cgroup with a quota.
3. **Steal time,** if it moved to a burstable or shared instance.
4. **Memory.** Look at reclaim stalls in `memory.pressure` and at a page cache now shared with a neighbour.
5. **Network.** Look at packets per second or connection-tracking limits on the shared host.
6. **Neighbours.** Correlate the latency with a neighbour's batch schedule.

If the cause is a noisy neighbour:
- raise the service's `cpu.weight`;
- protect its memory with `memory.min`;
- or move the batch job to its own pool.

Roll this service back to the previous placement while you investigate. The wave plan should make that a one-line change.

**Common mistake:** judging consolidation by host CPU average alone. Contention shows up as waiting (pressure, steal, throttling) and in tail latency, not in the utilisation number.

</details>

## Practice and references

**Exercise:** Run the simulation script locally. Then change the service time distribution to a constant 10 ms (`done = start + service_ms`) and rerun for one worker. How do p99 values at 90% utilisation compare, and what does that tell you about variable request sizes?

<details>
<summary>Answer key</summary>

With constant service times, queueing delay falls sharply. Theory says the average wait for a single worker is halved compared with exponential service times. In a real run with the same seed, the constant-service p99 at 90% utilisation was 232.9 ms, against 446.8 ms with exponential service. At 50% it was 43.4 ms against 92.9 ms.

The lesson: **variability** drives queueing. Workloads with mixed request sizes, such as a slow report endpoint next to fast reads, need more headroom than uniform ones. Splitting heavy requests into their own pool lets the fast pool run hotter safely.

It runs locally at no cost.

</details>

**References**

- Official: [Compute Optimizer rightsizing recommendation preferences](https://docs.aws.amazon.com/compute-optimizer/latest/ug/rightsizing-preferences.html) — Reading goal: understand CPU thresholds (P90, P95, P99.5), headroom presets and lookback periods.
- Official: [Compute Optimizer EC2 instance metrics](https://docs.aws.amazon.com/compute-optimizer/latest/ug/ec2-metrics-analyzed.html) — Reading goal: see which metrics are analysed and how memory is added with the CloudWatch agent.
- Official: [Control Group v2](https://docs.kernel.org/admin-guide/cgroup-v2.html) — Reading goal: understand `cpu.weight`, `memory.min` and `memory.high` for co-location.
- Official: [proc_stat(5)](https://man7.org/linux/man-pages/man5/proc_stat.5.html) — Reading goal: learn the CPU time fields, including steal.
- Study: [AWS Well-Architected Cost Optimization pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/cost-optimization.html) — Reading goal: connect rightsizing to cost practices.

**Related:** [L-004 Savings Plans commitment strategy](L-004-savings-plans-commitment-strategy.md) · [S-017 p99 latency spikes from CPU throttling](../03-senior/S-017-p99-latency-spikes-from-cpu-throttling.md) · [S-020 memory pressure and PSI](../03-senior/S-020-memory-pressure-page-cache-and-psi.md)
