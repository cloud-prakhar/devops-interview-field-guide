# P-018 · A service keeps dying with exit code 137: the OOM killer and cgroup limits

> “A worker in a container restarts every few hours. The logs just stop, and the exit code is 137. The host has plenty of free memory. What's killing it, how do you prove it, and what do you change?”

**ID:** P-018 · **Band:** Practitioner · **Technology:** Linux · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Performance · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You read **137 = 128 + 9**: the process got SIGKILL. With no one sending it by hand, the **out-of-memory (OOM) killer** is the prime suspect.
- You know limits are enforced per **control group (cgroup)**: a container or service can be OOM-killed at its own `memory.max` while the host has free memory.
- You can **prove it**:
  - the kernel log line (“Memory cgroup out of memory: Killed process …”);
  - the cgroup's `memory.events` (`oom_kill`);
  - the runtime's status, such as Docker `OOMKilled: true` or Kubernetes `reason: OOMKilled`.
- You decide between **raising the limit** and **fixing the memory use**: growth over time suggests a leak, a spike suggests a big request or batch.
- You know the levers: `memory.high` (throttling) versus `memory.max` (kill), `oom_score_adj`, and runtime settings such as heap limits.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Exit code 137 means the process died from signal 9, SIGKILL. Logs stopping mid-line fits, because SIGKILL gives no chance to log anything. The usual sender is the kernel's OOM killer.

‘The host has free memory’ doesn't rule that out. Containers and systemd services run in cgroups with their own memory limit, `memory.max` in cgroup v2. When the group reaches it and the kernel can't reclaim enough, the OOM killer runs inside that group, whatever the host's free memory.

To prove it: the kernel log (`journalctl -k` or `dmesg`) shows ‘Memory cgroup out of memory: Killed process <pid> (<name>)’ with the group's name. The cgroup's `memory.events` file has an `oom_kill` counter. Docker's `inspect` shows `OOMKilled: true`, and Kubernetes shows `Last State: Terminated, Reason: OOMKilled, Exit Code: 137`.

Then I'd look at the memory graph for the container. A steady climb to the limit is a leak or unbounded cache; a sudden spike is a big request or batch. For a leak, fix the code or bound the cache, maybe restart on a schedule as a stopgap. For legitimate peaks, raise the limit to the measured peak plus headroom, or cap the work, such as batch size or worker count. For runtimes with their own heap settings, like the JVM (Java Virtual Machine), make sure the heap is sized below the container limit, leaving room for non-heap memory. Finally, alert on memory approaching the limit and on OOM-kill events, so we find out before users do.”

</details>

## How it works and why

**The OOM killer.** When memory can't be reclaimed, the kernel picks a process and sends it SIGKILL. It picks by a “badness” score, mainly memory use, adjusted by `/proc/<pid>/oom_score_adj` (from −1000, never kill, to +1000, kill first). SIGKILL can't be caught (see [F-019](../01-foundations/F-019-sigterm-versus-sigkill.md)), so the program can't log or clean up.

**Two kinds of OOM.**
- **System-wide**: the whole machine is out of memory.
- **Cgroup OOM**: the group reached its `memory.max`. The kernel documentation calls `memory.max` the “memory usage hard limit”: if usage reaches it and can't be reduced, “the OOM killer is invoked in the cgroup”. This is what kills containers and services on hosts with plenty of free memory.

**cgroup v2 memory files.**

| File | Meaning |
| --- | --- |
| `memory.max` | Hard limit; reaching it triggers reclaim, then OOM kill in the group |
| `memory.high` | Throttle limit; over it, the group's processes are slowed and pushed into reclaim, but not killed |
| `memory.current` / `memory.peak` | Current and peak usage |
| `memory.events` | Counters: `high`, `max`, `oom`, `oom_kill` |
| `memory.oom.group` | If set to 1, kill the whole group together instead of one process |

**Who sets the limit.**
- Docker: `--memory`.
- systemd: `MemoryMax=` and `MemoryHigh=` in a unit.
- Kubernetes: the container's `resources.limits.memory`. The documentation says memory limits “are enforced by the kernel with out of memory (OOM) kills”.

**Why the kill can surprise you.**
- Page cache used by the group counts too. The kernel reclaims it first, so it rarely causes a kill by itself, but heavy file I/O inside a tight limit adds pressure.
- Runtimes reserve memory beyond what the application “sees”. A JVM heap (`-Xmx`) equal to the container limit leaves no room for thread stacks, metaspace and native buffers.
- Multiple worker processes each grow independently; the limit applies to their sum.

The diagram shows what happens as a container's memory grows. Blue is normal, purple throttling, red the kill.

```mermaid
flowchart LR
  U["Usage grows"] -->|"below memory.high"| N["Normal operation"]
  U -->|"above memory.high"| T["Throttled and reclaimed<br/>memory.events: high++"]
  T -->|"reaches memory.max,<br/>reclaim fails"| O["OOM killer in this cgroup<br/>memory.events: oom_kill++"]
  O -->|"SIGKILL to the largest task"| K["Exit 137<br/>OOMKilled: true"]
  K -->|"restart policy"| U
  classDef ok fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef warn fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class U,N ok
  class T warn
  class O,K bad
```

## Worked example

Real output from a local test: a container limited to 64 MiB, running Python that allocates 1 MiB at a time.

```text
$ docker run --name oomdemo --memory=64m --memory-swap=64m python:3.12-alpine python -c "..."
allocated 0 MiB
allocated 16 MiB
allocated 32 MiB
allocated 48 MiB
$ echo $?
137
$ docker inspect oomdemo --format '{{.State.OOMKilled}} {{.State.ExitCode}}'
true 137
```

The cgroup's own counters, read from inside a container after its child process was killed:

```text
$ docker run --rm --memory=64m --memory-swap=64m python:3.12-alpine sh -c \
    'python -c "b=[bytearray(1<<20) for _ in range(200)]"; echo "python exit=$?"; cat /sys/fs/cgroup/memory.events'
Killed
python exit=137
low 0
high 0
max 142
oom 1
oom_kill 1
oom_group_kill 0
```

The host's kernel log (from `journalctl -k`; host name and container ID shortened):

```text
kernel: python invoked oom-killer: gfp_mask=0x100cca(GFP_HIGHUSER_MOVABLE), order=0, oom_score_adj=0
kernel: oom-kill:constraint=CONSTRAINT_MEMCG,...,oom_memcg=/system.slice/docker-9013a26d….scope,task=python,pid=52027,uid=0
kernel: Memory cgroup out of memory: Killed process 52027 (python) total-vm:72916kB, anon-rss:64636kB, ...
```

`CONSTRAINT_MEMCG` and `Memory cgroup out of memory` show it was the group's limit, not the whole host.

In Kubernetes the same event looks like this (illustrative):

```text
$ kubectl describe pod worker-7d9c
    Last State:     Terminated
      Reason:       OOMKilled
      Exit Code:    137
    Restart Count:  6
```

## What changes if…

**Follow-up:** “The graphs show the worker's memory climbs steadily for hours, then it's killed and starts again. The team asks you to just double the limit. What do you say?”

<details>
<summary>Answer</summary>

Doubling the limit only doubles the time between crashes if it's a leak, and it takes memory from other workloads on the node. First confirm the shape: a steady climb that never flattens, even at constant load, points to a leak or an unbounded cache. Then:
- take a heap or memory profile from a running instance;
- check caches and queues for missing size limits;
- check whether per-request objects are kept by mistake.

While that's fixed, a controlled restart below the limit, such as recycling workers after N jobs, is better than a SIGKILL mid-job. Set the limit from the measured steady-state peak plus headroom, and alert when usage crosses, say, 85% of the limit.

**Common mistake:** removing the limit entirely. A leak then grows until the **node** runs out of memory, and the system-wide OOM killer may kill something else, such as a neighbouring service or an agent the node needs.

</details>

## Practice and references

**Exercise:** With Docker on your own machine, reproduce the OOM kill above with `--memory=64m --memory-swap=64m`. Then run the same container with `--memory=256m` and confirm it survives. Finally, find the kernel's message for your test in `journalctl -k` or `dmesg`. Containers are removed when they exit (or with `docker rm`).

<details>
<summary>Answer key</summary>

With 64 MiB, the Python process is killed after allocating somewhere around 50–60 MiB; the exact point depends on the interpreter's own memory and the image. The exit code is 137, `docker inspect` shows `OOMKilled` true, and the kernel logs “Memory cgroup out of memory: Killed process …”. With 256 MiB the 200 MiB allocation completes and the container exits 0. Reading the kernel log may need `sudo` on some systems. No cloud resources are used.

</details>

**References**

- Official: [Control Group v2: memory](https://docs.kernel.org/admin-guide/cgroup-v2.html) — Reading goal: learn `memory.max`, `memory.high`, `memory.events` and `memory.oom.group`.
- Official: [proc_pid_oom_score_adj(5) — Linux manual page](https://man7.org/linux/man-pages/man5/proc_pid_oom_score_adj.5.html) — Reading goal: see how to make a process more or less likely to be chosen.
- Official: [systemd.resource-control](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html) — Reading goal: set `MemoryMax=` and `MemoryHigh=` for a service.
- Official: [Resource Management for Pods and Containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) — Reading goal: understand how Kubernetes memory limits become OOM kills.
- Official: [Assign Memory Resources to Containers and Pods](https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/) — Reading goal: reproduce `OOMKilled` and read the container status.
- Study: [Docker: Resource constraints](https://docs.docker.com/engine/containers/resource_constraints/) — Reading goal: see how `--memory` and `--memory-swap` interact.

**Related:** [F-019 SIGTERM versus SIGKILL](../01-foundations/F-019-sigterm-versus-sigkill.md) · [P-017 high load, low CPU](P-017-high-load-low-cpu.md)
