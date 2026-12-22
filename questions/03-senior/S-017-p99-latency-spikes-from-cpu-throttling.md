# S-017 · p99 latency spikes while CPU looks idle: CFS throttling

> “An API's p99 latency jumps from 120 ms to over 500 ms several times a minute. Its dashboard shows average CPU at 40 to 70% of the container's limit, and nodes are mostly idle. Nothing in the code changed, but the team recently lowered CPU limits to save money. What's going on?”

**ID:** S-017 · **Band:** Senior · **Technology:** Linux · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Performance, Reliability · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You suspect **CPU bandwidth throttling** when latency is bad but average CPU looks fine, especially after a change to limits.
- You explain the mechanism: quota per **period** (100 ms by default), shared by all threads in the cgroup. A burst of parallel work can use the whole quota early in the period, and then every thread waits for the next period.
- You prove it with numbers: `cpu.stat` fields `nr_periods`, `nr_throttled` and `throttled_usec`, or the container metrics built on them.
- You know that per-minute averages hide 100 ms bursts.
- You offer fixes with trade-offs:
  - raise or remove the limit while keeping requests;
  - match thread pools to the limit;
  - `cpu.max.burst`;
  - scale out.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Latency spikes with low average CPU, right after lowering limits, point me at CFS bandwidth throttling.

A CPU limit becomes a quota per period in the cgroup: with cgroup v2, `cpu.max` holds quota and period, by default a 100 millisecond period. All threads in the container share that quota. If the service handles a burst with eight threads in parallel on a node with plenty of cores, it can burn a 200 millisecond quota in 25 milliseconds of wall time. Then the whole container is paused until the next period starts. Requests in flight wait up to 75 milliseconds, sometimes several periods in a row. Average CPU over a minute still looks moderate, because the bursts are short.

To prove it, I'd read `/sys/fs/cgroup/cpu.stat` in the container, or the `container_cpu_cfs_throttled_periods_total` metric if we scrape cAdvisor. If `nr_throttled` is a large share of `nr_periods` and the spikes line up with it, that's the cause.

Fixes, in order:
- Raise the limit back. For latency-sensitive services, consider setting requests but no CPU limit, since requests already set the share under contention.
- Size thread pools and runtimes to the limit, not to the node's core count. Go 1.25 does this by default now, other runtimes may not.
- Use `cpu.max.burst` if the platform supports it.
- Scale out with more replicas, rather than packing more work under a tight limit.

And I'd tell the team the saving was not real: it moved the cost into latency.”

</details>

## How it works and why

**CPU bandwidth control.** The kernel's fair-class scheduler can cap a cgroup's CPU time. In cgroup v2 the file `cpu.max` holds `$MAX $PERIOD`, for example `200000 100000`: up to 200 ms of CPU time in each 100 ms period, which is “2 CPUs”. The default is `max 100000`, no limit. The quota is handed to each CPU's run queue in slices as threads become runnable. Once the quota for the period is used up, the cgroup's threads are **throttled**, meaning not scheduled, until the period refreshes. (Linux 6.6 began moving the fair class from CFS to EEVDF scheduling; bandwidth control and its statistics work the same way.)

**Why averages lie.** A limit of 1 CPU allows 100 ms of CPU in each 100 ms of wall time. Four threads running in parallel use that in 25 ms, then all four stop for 75 ms. A request that needs 50 ms of CPU on one thread now takes much longer in wall time, and its latency depends on where in the period it started. A per-minute CPU graph sees 60% average use and looks healthy.

**The evidence.** `cpu.stat` reports:
- `nr_periods`: enforcement periods that have elapsed;
- `nr_throttled`: periods where the group hit its limit;
- `throttled_usec`: total time throttled;
- `nr_bursts` and `burst_usec`: periods and time where burst was used.

These are the group's own limits only. A parent's limit shows in `cpu.stat.local`. In Kubernetes, the kubelet's cAdvisor metrics `container_cpu_cfs_periods_total` and `container_cpu_cfs_throttled_periods_total` expose the same counters. A throttled ratio above a few percent on a latency-sensitive service deserves a look.

**Requests versus limits in Kubernetes.** Kubernetes turns a CPU limit into a hard limit the kernel enforces by throttling. A CPU request is a **weight**: under contention, containers with larger requests get more CPU time. So a pod with a request and no limit is guaranteed its share when the node is busy, and can use idle CPU when it isn't. The trade-off is noisy-neighbour risk and less predictable capacity planning, so some platforms keep limits but set them well above requests.

**Runtimes and thread pools.** A runtime that sizes worker pools from the node's core count (say 16) inside a 2-CPU limit creates exactly the bursty parallelism that throttles. Go 1.25 made `GOMAXPROCS` respect the cgroup CPU limit by default. For other runtimes, set the pool size explicitly.

**Burst.** `cpu.max.burst` lets a group bank unused quota and spend it in a later period, up to the burst value. That smooths short spikes, at the cost of more interference with neighbours. Whether you can set it depends on your kernel and container runtime.

The diagram shows one 100 ms period with a 1-CPU limit and four busy threads. Green is running, red is throttled.

```mermaid
flowchart LR
  A["t = 0 ms<br/>period starts,<br/>quota 100 ms"] -->|"4 threads run<br/>in parallel"| B["t = 25 ms<br/>quota used up"]
  B -->|"all threads throttled"| C["t = 25 to 100 ms<br/>no CPU for the container"]
  C -->|"next period refills quota"| D["t = 100 ms<br/>run again"]
  classDef run fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class A,B,D run
  class C stop
```

## Worked example

Real measurements from a local test (Docker on a 16-core WSL2 machine, cgroup v2). A Python script runs 20 rounds of 4 parallel CPU-bound “requests”, sleeping 200 ms between rounds, then prints latency and the container's `cpu.stat`.

```text
== limit: --cpus=4
workers=4 requests=80 p50=122ms p99=138ms max=141ms
nr_periods 74 | nr_throttled 1 | throttled_usec 648
cpu.max: 400000 100000

== limit: --cpus=1
workers=4 requests=80 p50=467ms p99=568ms max=575ms
nr_periods 146 | nr_throttled 102 | throttled_usec 22265410
cpu.max: 100000 100000
```

With a 1-CPU limit, the same work took about four times as long per request. The container was throttled in 102 of 146 periods, about 22 seconds in total. Yet its total CPU use was 11.5 seconds over a run of about 15 seconds (including container start), under one core on average, so a per-minute graph would show it below its limit.

Checking a live container or pod:

```text
$ cat /sys/fs/cgroup/cpu.max
100000 100000
$ cat /sys/fs/cgroup/cpu.stat
usage_usec 11489099
...
nr_periods 146
nr_throttled 102
throttled_usec 22265410
```

A PromQL query for the throttled ratio per container, as a starting point:

```text
sum by (namespace, pod, container) (rate(container_cpu_cfs_throttled_periods_total[5m]))
/
sum by (namespace, pod, container) (rate(container_cpu_cfs_periods_total[5m]))
```

## What changes if…

**Follow-up:** “Finance pushes back: without CPU limits, one noisy service could starve others. How do you reduce throttling without removing limits?”

<details>
<summary>Answer</summary>

Keep limits but make bursts fit them:

- size thread and worker pools to the limit (for example, no more than about the number of CPUs in the limit);
- set the limit higher than the request, so the pod has room for bursts while capacity planning uses requests;
- use `cpu.max.burst` where the platform allows;
- scale out horizontally so each replica handles less concurrent work.

Protect other services with requests sized from real usage, so the scheduler's weighting gives each its fair share under contention, and alert on throttled ratio so tight limits are visible.

**Common mistake:** reading average CPU utilisation against the limit and concluding there's headroom. Throttling happens within 100 ms periods, far below any dashboard's resolution, so only the throttling counters tell you.

</details>

## Practice and references

**Exercise:** Run a short CPU-heavy job in a container twice, with `--cpus=1` and with no limit, using several parallel workers. Read `/sys/fs/cgroup/cpu.stat` inside the container at the end of each run and compare `nr_throttled` with `nr_periods`.

<details>
<summary>Answer key</summary>

Without a limit, `cpu.max` shows `max 100000`, and `nr_periods` and `nr_throttled` stay at 0, because bandwidth control isn't active. With `--cpus=1`, `cpu.max` shows `100000 100000`. With more busy workers than the limit, `nr_throttled` is a large share of `nr_periods`, `throttled_usec` grows, and per-task wall time rises, even though total CPU seconds barely change. With a single worker, throttling stays at zero (in my run: 66 periods, 0 throttled), because one thread can't use more than 100 ms in a 100 ms period. That's why parallelism, not average load, is what triggers throttling. Everything runs locally at no cost; remove the containers afterwards (`--rm` does it).

</details>

**References**

- Official: [CFS Bandwidth Control](https://docs.kernel.org/scheduler/sched-bwc.html) — Reading goal: understand quota, period, slices, burst and the `cpu.stat` fields.
- Official: [Control Group v2: CPU controller](https://docs.kernel.org/admin-guide/cgroup-v2.html) — Reading goal: read `cpu.max`, `cpu.max.burst`, `cpu.stat` and `cpu.stat.local`.
- Official: [Resource Management for Pods and Containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) — Reading goal: see how requests become weights and limits become throttling.
- Official: [EEVDF Scheduler](https://docs.kernel.org/scheduler/sched-eevdf.html) — Reading goal: know that the fair class moved from CFS to EEVDF from Linux 6.6.
- Study: [cAdvisor Prometheus metrics](https://github.com/google/cadvisor/blob/master/docs/storage/prometheus.md) — Reading goal: find the CFS period and throttling counters.
- Study: [Go 1.25 release notes: container-aware GOMAXPROCS](https://go.dev/doc/go1.25) — Reading goal: see how a runtime adapts its parallelism to cgroup limits.

**Related:** [P-018 OOM killer and cgroup memory](../02-practitioner/P-018-oom-killer-and-cgroup-memory.md) · [P-017 high load, low CPU](../02-practitioner/P-017-high-load-low-cpu.md)
