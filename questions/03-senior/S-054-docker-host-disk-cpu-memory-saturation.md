# S-054 · The Docker host is slow and its disk is 96% full

> “One Docker host runs about thirty containers. The disk is at 96% and growing by several gigabytes a day, and `docker system df` accounts for less than half of it. At the same time, one API on that host got slower at peak, though the host's CPU is only 35% busy. Someone suggests a nightly `docker system prune -af --volumes`. Take it from there.”

**ID:** S-054 · **Band:** Senior · **Technology:** Docker · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Performance, Reliability, Cost · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **You protect the host first,** with the least destructive action, and never prune volumes blindly.
- **You know what `docker system df` leaves out:** container log files.
- **Slow with an idle host means a per-container limit.** You look at throttling, not at average CPU.
- **You read memory correctly:** page cache isn't a leak, and the number in `docker stats` isn't all of it.
- **You fix the growth, not only the level:** log rotation, build cache limits, data in volumes, alerts.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“At 96%, the disk is urgent: when it's full, databases stop writing and containers can't start. But I'd say no to that prune. It deletes every image that isn't in use, including the ones we'd roll back to, plus unused anonymous volumes, which may hold real data. And it wouldn't fix this, because more than half the space isn't in Docker's own report.

What the report leaves out is container logs. The default `json-file` driver has no size limit, so one chatty container can write gigabytes. I'd check with `du` in the containers directory. If it's one big log, I'd truncate that file as an emergency step, after saving what we need. Next, I'd remove old build cache and dangling images.

Then I'd stop the growth: set rotation for logs. The setting applies only to newly created containers, so I'd recreate the worst ones first.

For the slow API: the host is at 35%, so the host isn't short of CPU. I'd look at that container's `cpu.stat`. If `nr_throttled` is climbing, it's hitting its own limit. Averages hide this, because the limit applies in 100-millisecond periods. I'd raise the limit or reduce the number of threads, and compare latency before and after.

I'd also check whether the two are connected. A nearly full or busy disk slows everyone, so I'd look at I/O wait and pressure as well. Two symptoms on one host can still have two causes.”

</details>

## How it works and why

**Where a Docker host's disk goes.**

| What | In `docker system df`? | How it grows | How to limit it |
| --- | --- | --- | --- |
| Images | Yes | Every release leaves the old one | Prune by age; keep rollback versions |
| Writable layers | Yes, under containers | Apps writing inside the container | Volumes; read-only root filesystem |
| Volumes | Yes | Real data, and forgotten anonymous volumes | Review by owner; never automatically |
| Build cache | Yes | Builds on this host | Build elsewhere, or set a cache limit |
| **Container logs** | **No** | `json-file` without rotation | `local` driver, or `max-size` and `max-file` |

**CPU: a limit is a budget per period.** `--cpus 0.2` allows 20 ms of CPU in each 100 ms period. When it's used up, *all* the container's threads wait for the next period, even if the host is idle. That appears as latency, not as high CPU. Compare `--cpu-shares`, which is a weight that matters only when CPUs are busy.

**Memory: which number?** The kernel counts page cache as part of the container's use. `docker stats` subtracts inactive cache, so it shows less than `memory.current`. Cache is given back under pressure. A leak appears in `anon`, which isn't.

**The writable layer is slow for the wrong work.** The first write to a file from the image copies the entire file. Volumes bypass OverlayFS, so databases and heavy writes belong there.

The diagram is the order I'd work in. Red is the immediate risk, amber the diagnosis, green the lasting fixes.

```mermaid
flowchart TD
  A["Disk 96%, API slow"] -->|"track 1: protect the host"| B{"docker system df<br/>explains it?"}
  B -->|"no: du on containers dir"| L["Huge json-file logs"]
  B -->|"yes"| P["Old images, build cache"]
  L -->|"save, truncate one file"| S["Space back in minutes"]
  P -->|"prune by age, no volumes"| S
  S -->|"stop the growth"| F1["Log rotation, build elsewhere,<br/>alert at 75%"]
  A -->|"track 2: slow API"| C{"nr_throttled rising?"}
  C -->|"yes"| T["Hits its own CPU limit"]
  C -->|"no"| IO["Check disk and memory pressure,<br/>then dependencies"]
  T -->|"right-size, compare p99"| F2["Limits based on measurements"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef diag fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class A bad
  class B,C,L,P,T,IO diag
  class S,F1,F2 good
```

## Worked example

Real runs on Docker Engine 29.1.3 with cgroup v2.

**The hidden logs.** Three containers each wrote the same 200 MiB to standard output:

| Log settings | Size on disk |
| --- | ---: |
| `json-file`, default | 510.7 MiB |
| `json-file`, `max-size=10m`, `max-file=3` | 24.3 MiB |
| `local`, default | 23.9 MiB |

The default stored 2.5 times the original, because each line is wrapped in JSON with a timestamp. And Docker's own view of these containers showed nothing:

```text
$ docker ps -as --format '{{.Names}} writable layer: {{.Size}}'
l54a writable layer: 0B (virtual 8.3MB)
```

**Find the largest logs, and which container each belongs to:**

```bash
sudo du -sh /var/lib/docker/containers/* | sort -rh | head -5
docker inspect -f '{{.Name}} {{.LogPath}}' <id>
sudo truncate -s 0 "$(docker inspect -f '{{.LogPath}}' <id>)"    # emergency only; loses that log
```

**The lasting setting,** in `/etc/docker/daemon.json`. It needs a daemon restart, and applies only to containers created afterwards:

```json
{"log-driver": "local", "log-opts": {"max-size": "20m", "max-file": "5"}}
```

Check first whether a log collector reads the JSON files directly. If so, keep `json-file` and set the same two options.

**Throttling on an idle host.** The same CPU work, with two limits, for 10 seconds:

| | `--cpus 1` | `--cpus 0.2` |
| --- | ---: | ---: |
| Median time per request | 14 ms | 73 ms |
| 99th percentile (p99) | 19 ms | 82 ms |
| `nr_throttled` / `nr_periods` | 0 / 101 | 102 / 103 |

Each request needs about 14 ms of CPU. With a budget of 20 ms per period, nearly every period ran out.

**Memory, three ways.** A container that wrote a 150 MB file and holds 40 MB in memory:

```text
$ docker stats --no-stream --format '{{.MemUsage}}' m54
45.6MiB / 256MiB
$ cat memory.current            -> 158756864    (151 MiB)
$ grep -E '^(anon|file) ' memory.stat
anon 44253184                   (42 MiB: the program's own memory)
file 110247936                  (105 MiB: page cache, can be given back)
```

An alert on `memory.current` alone would have reported this as three times higher than it really is.

**A safer clean-up job:**

```bash
docker image prune -af --filter "until=720h"     # unused images older than 30 days
docker builder prune -af --filter "until=168h"   # build cache older than 7 days
docker container prune -f --filter "until=168h"  # containers stopped long ago
```

There's no volume prune in it. For images, `until` uses the *creation* time, not when it was last used, so an old but still useful rollback image can be deleted. Make sure those are in your registry.

## What changes if…

**Follow-up:** “After you raise the API's CPU limit, throttling stops, but p99 is still high, and only when a nightly report container runs. The report has no limits. What now?”

<details>
<summary>Worked answer</summary>

Now it's contention between containers, a noisy neighbour. I'd find out which resource, using pressure stall information (PSI) for the API's cgroup: `cpu.pressure`, `io.pressure` and `memory.pressure`. Whichever rises during the report is what the API is waiting for.

| Pressure | Meaning | Action |
| --- | --- | --- |
| CPU | They compete for CPU time | Lower `--cpu-shares` for the report, or a `--cpus` limit |
| I/O | The report fills the disk queue | `--device-read-bps`, a separate disk, or another host |
| Memory | The report pushes out the API's cache | `--memory` on the report; `--memory-reservation` for the API |

The first step is a limit on the report: it's a batch job and can take longer. Then I'd consider moving it. If the API has a latency objective, it shouldn't share a host with unlimited batch jobs.

**Common mistake:** giving every container a tight CPU limit “for fairness”. That adds throttling to services that would have been fine. Use shares for fairness, and hard limits for workloads that must never take over.

</details>

## Practice and references

### Worked cost exercise

Hypothetical price: USD 0.10 per GB-month for the disk. A host runs 30 containers. Four of them each write 1.2 GB of raw logs a day, with the default driver, and are never recreated.

1. Using the 2.5× overhead measured above, how much disk do they use after 30 days, and what does it cost on a fleet of 40 such hosts?
2. What's the maximum for all 30 containers with `max-size=20m` and `max-file=5`?

<details>
<summary>Answer key</summary>

1. 4 × 1.2 × 2.5 = 12 GB a day, so 360 GB per host after 30 days. For 40 hosts: 14,400 GB × 0.10 = **USD 1,440 a month**, still growing by the same amount every month. The more likely result is a full disk and an outage.
2. 30 × 20 MB × 5 = 3,000 MB, about **3 GB** per host, or USD 12 a month for the fleet.

The overhead depends on line length: short lines are worse. The saving is real only if you send logs somewhere else first, so include the cost of the logging service.

</details>

**Exercise:** On your own machine, run a container that prints 50 MB with the default driver, and once more with `--log-driver local`. Compare `docker system df`, `docker ps -as` and the size of the containers directory. Which of the three shows the difference?

<details>
<summary>Answer key</summary>

Only the directory. Neither Docker command counts log files. That's why host-level disk monitoring is necessary even when your Docker dashboards look healthy. Remove both containers afterwards; that deletes their logs.

</details>

**References**

- Official: [Configure logging drivers](https://docs.docker.com/engine/logging/configure/) — Reading goal: read the warning about disk use, and why `json-file` is still the default.
- Official: [Resource constraints](https://docs.docker.com/engine/containers/resource_constraints/) — Reading goal: compare `--cpus` with `--cpu-shares`, and the memory options.
- Official: [docker container stats](https://docs.docker.com/reference/cli/docker/container/stats/) — Reading goal: learn how the memory figure is calculated.
- Official: [Prune unused Docker objects](https://docs.docker.com/engine/manage-resources/pruning/) — Reading goal: know what `-a`, `--volumes` and `until` change.
- Study: [OverlayFS storage driver: performance](https://docs.docker.com/engine/storage/drivers/overlayfs-driver/#overlayfs-and-docker-performance) — Reading goal: understand the cost of the first write to a large file.

**Related:** [F-020 disk full, but `du` disagrees](../01-foundations/F-020-disk-full-but-du-disagrees.md) · [S-017 CPU throttling in depth](S-017-p99-latency-spikes-from-cpu-throttling.md) · [S-020 memory pressure](S-020-memory-pressure-page-cache-and-psi.md) · [L-054 registry and build costs](../04-lead/L-054-docker-build-registry-storage-cost.md)
