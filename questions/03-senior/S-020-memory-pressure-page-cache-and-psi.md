# S-020 · Memory pressure without OOM: page cache, refaults and PSI

> “A service has never been OOM-killed, and its container uses 230 MB of a 256 MB limit, but it's slower than it was. Someone says ‘memory is fine, it's not near the limit and nothing got killed’. Explain why memory can still be the problem, and how you'd measure it.”

**ID:** S-020 · **Band:** Senior · **Technology:** Linux · **Style:** Concept · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Performance, Reliability · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You separate **anonymous** memory (heap, stacks: can only go to swap) from **file-backed** memory (page cache: can be dropped and re-read).
- You explain that “used” memory includes cache, so “near the limit” is normal and not by itself a problem. The question is whether the kernel has to *keep evicting pages the workload still needs*.
- You know the signals:
  - **refaults** (`workingset_refault_file`): pages that were evicted and then needed again;
  - **PSI** (pressure stall information) `some` and `full`: the share of time tasks are stalled waiting for memory.
- You know `memory.high` throttles and reclaims without killing, while `memory.max` ends in the OOM killer.
- You connect it to operations: Kubernetes eviction uses the working set, not total usage, and PSI can drive alerts or autoscaling.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A container's memory use has two very different parts. Anonymous memory is heap and stacks. Without swap it can't be reclaimed, so if it hits the limit you get an OOM kill. File-backed memory is the page cache: copies of file data the kernel keeps so the next read is fast. The kernel can drop clean cache pages at any time, so usage near the limit is normal and healthy, as long as the cache holds what you need.

The problem appears when anonymous memory grows and squeezes the cache below the workload's working set. Then every read evicts a page that will be needed again soon. Nothing gets killed, but reads go to disk and tasks wait inside the kernel's reclaim path. That's slower, not broken, so nobody notices until latency moves.

I'd measure two things in the cgroup. `memory.stat` has `workingset_refault_file`: how many evicted file pages had to be read back. A climbing rate means the cache is thrashing. And `memory.pressure` is PSI: the `some` line is the share of time at least one task was stalled on memory, and `full` is the share when all non-idle tasks were stalled. In a test I ran, adding 190 MB of heap to a 256 MB container made a file read twice as slow, with 1.9 million refaults and memory pressure around 2% over ten seconds. There was no OOM kill.

Fixes: raise the limit, or shrink the heap so the working set fits. Alert on PSI and refault rate, not on ‘percent of limit used’, which includes cache.”

</details>

## How it works and why

**Two kinds of memory.** `memory.stat` in a cgroup v2 group splits usage into `anon` (anonymous: heap, stacks, private mappings) and `file` (page cache, file-backed mappings). Anonymous pages can only be reclaimed by swapping, so with no swap they stay until the process frees them. Clean file pages can be dropped and read again later; dirty ones are written back first. The kernel uses spare memory for cache on purpose.

**Why “used” misleads.** `/proc/meminfo`'s `MemAvailable` estimates how much memory is available for new applications without swapping. It counts reclaimable cache, unlike `MemFree`. In containers, a usage metric that includes cache will sit near the limit on any busy service. Kubernetes' kubelet computes `memory.available` for eviction from the working set: it excludes `inactive_file`, the file pages on the inactive list, because it assumes those can be reclaimed under pressure.

**Reclaim, refaults and thrashing.** When a cgroup nears its limit, the kernel reclaims pages, preferring cold ones. If the working set no longer fits, it evicts pages that are needed again soon. `workingset_refault_file` counts refaults: previously evicted file pages that had to be read back in. A rising refault rate is the sign of cache thrashing. Tasks also spend time in direct reclaim, freeing memory before they can allocate.

**PSI.** Pressure stall information reports, per resource (CPU, memory, I/O), how much time work was stalled:
- **some**: the share of time at least some tasks were stalled on the resource;
- **full**: the share of time all non-idle tasks were stalled at once, so no productive work happened;
- averages over 10, 60 and 300 seconds, plus `total`, the absolute stall time in microseconds, which catches short spikes that barely move the averages.

System-wide values are in `/proc/pressure/memory`. Each cgroup has `memory.pressure`.

**memory.high versus memory.max.** `memory.max` is the hard limit; if reclaim can't get below it, the OOM killer runs. `memory.high` is a throttle limit: above it, the group's processes are throttled and put under heavy reclaim, and the OOM killer is never invoked. The kernel docs call `memory.high` the main mechanism to control memory usage, and suggest monitoring to act on the resulting pressure.

The diagram shows the path from growing heap to slow reads. Blue is normal, purple is pressure, red is the outcome.

```mermaid
flowchart LR
  A["Heap (anon) grows"] -->|"less room in limit"| B["Kernel reclaims<br/>page cache"]
  B -->|"working set no longer fits"| C["Needed pages evicted"]
  C -->|"read again from disk:<br/>workingset_refault_file rises"| D["Tasks stall in reclaim<br/>and I/O: PSI some/full rise"]
  D -->|"no OOM, just slower"| E["Latency up"]
  A -.->|"anon exceeds memory.max<br/>with no swap"| F["OOM kill"]
  classDef norm fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef press fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class A,B norm
  class C,D press
  class E,F bad
```

## Worked example

Real measurements from a local test (Docker with cgroup v2, `--memory=256m --memory-swap=256m`, so no swap). A script writes a 150 MB file and reads it repeatedly, first with little heap, then after filling a 190 MB `bytearray`.

```text
phase 1: 150MB file, little anon memory
  read 0.03s
  anon 9MB file 150MB refaults 0
   some avg10=0.00 avg60=0.00 avg300=0.00 total=0
phase 2: +190MB anon in a 256MB cgroup
  60 reads, avg 0.06s each
  anon 199MB file 55MB refaults 1930099
   some avg10=1.92 avg60=0.38 avg300=0.08 total=313665
memory.max 268435456
oom 0
oom_kill 0
```

How to read it:
- In phase 1 the whole file fits in cache, so each read is a memory copy: 0.03 s, no refaults, no pressure.
- In phase 2 the heap leaves room for only 55 MB of cache. Every pass over the 150 MB file evicts pages it will need on the next pass, so there are 1.9 million refaults (4 KB pages; that's about 7.4 GB re-read). Reads take twice as long.
- The `some` line shows tasks stalled on memory about 2% of the last 10 seconds, and `total` shows 0.31 seconds of stall in all.
- `memory.events` shows no OOM. The container would look healthy on an “OOM kills” dashboard.

The disk here is a fast local virtual disk, which kept the slowdown small; on network storage, the same refaults would cost much more.

Commands for a live container or pod (cgroup v2):

```text
$ cat /sys/fs/cgroup/memory.pressure
$ grep -E '^(anon|file|workingset_refault_file) ' /sys/fs/cgroup/memory.stat
$ cat /sys/fs/cgroup/memory.events
```

## What changes if…

**Follow-up:** “The team wants to alert on memory. Which signal do you choose, and what's the threshold?”

<details>
<summary>Answer</summary>

Alert on **pressure**, not usage. A good first alert is memory PSI `some` avg60 above a few percent for several minutes on a latency-sensitive service, with the refault rate on the same dashboard for diagnosis. Keep a separate alert for OOM kills (`memory.events` `oom_kill`, or the container runtime's restart reason). Set thresholds by watching normal behaviour for a week. Batch jobs tolerate more pressure than an API, so don't use one value for everything.

**Common mistake:** alerting at “90% of the memory limit used”. Usage includes page cache, so a healthy service that reads files sits at 90% all day and the alert gets ignored. When it really is in trouble, the same number gives no extra warning.

</details>

## Practice and references

**Exercise:** Run a container with `--memory=256m --memory-swap=256m`. Inside, write a 150 MB file and read it a few times; record `memory.stat` (`anon`, `file`, `workingset_refault_file`) and `memory.pressure`. Then allocate about 190 MB of heap and read the file 60 more times. Compare.

<details>
<summary>Answer key</summary>

Before the allocation, `file` is about the file's size, refaults stay at 0 and PSI is zero. After it, `anon` is about 200 MB, `file` drops to whatever is left under the limit, refaults climb into the millions over many passes, and `some` avg10 rises above zero. Reads get slower. `memory.events` shows `oom_kill 0`. If you allocate more heap than fits, you'll instead see an OOM kill and exit code 137, as in [P-018](../02-practitioner/P-018-oom-killer-and-cgroup-memory.md). The test is local and free; `--rm` removes the container.

</details>

**References**

- Official: [PSI: Pressure Stall Information](https://docs.kernel.org/accounting/psi.html) — Reading goal: learn what `some`, `full` and `total` mean and how to set triggers.
- Official: [Control Group v2: memory controller](https://docs.kernel.org/admin-guide/cgroup-v2.html) — Reading goal: read `memory.high`, `memory.max`, `memory.stat` refault counters and `memory.pressure`.
- Official: [proc_meminfo(5)](https://man7.org/linux/man-pages/man5/proc_meminfo.5.html) — Reading goal: understand `MemAvailable` versus `MemFree`.
- Official: [Node-pressure eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/) — Reading goal: see how the kubelet computes available memory without inactive file pages.
- Study: [Brendan Gregg: Linux performance](https://www.brendangregg.com/linuxperf.html) — Reading goal: place memory pressure among the other resources you check.

**Related:** [P-018 OOM killer and cgroup memory](../02-practitioner/P-018-oom-killer-and-cgroup-memory.md) · [S-017 p99 spikes from CPU throttling](S-017-p99-latency-spikes-from-cpu-throttling.md)
