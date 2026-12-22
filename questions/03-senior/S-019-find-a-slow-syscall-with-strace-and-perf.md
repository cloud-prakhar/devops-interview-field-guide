# S-019 · Find the slow system call with strace and perf

> “A service's request time went from 0.5 ms to 3.5 ms after a library upgrade. CPU use dropped, not rose. There's no profiler built into the service. Show me, hands on, how you'd find where the time goes, without making production worse.”

**ID:** S-019 · **Band:** Senior · **Technology:** Linux · **Style:** Hands-on · **Roles:** SRE, DevOps · **Domains:** Performance, Reliability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You recognise **off-CPU time**: slower requests with *lower* CPU use means the process is waiting, on I/O, locks, the network or sleeps, not computing.
- You use the right tool for each question:
  - `strace -c -w` and `strace -T` to see which system calls take wall-clock time;
  - `perf top` or `perf record` for on-CPU hot spots;
  - `perf trace` as a lower-overhead strace.
- You know a trap: `strace -c` by default sums **system CPU time**, not wall-clock time, so a call that *waits* looks cheap unless you add `-w`.
- You respect the **overhead**: plain strace stops the process at every system call. You filter with `-e trace=` and `--seccomp-bpf`, attach briefly with `-p`, and prefer one instance out of rotation.
- You turn the finding into a fix and a durability trade-off, for example `fsync` per log line.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Slower with less CPU means the process spends more time waiting. So I want to see what it waits on, and system calls are where a process waits on the kernel.

On one instance, ideally taken out of the load balancer, I'd attach strace for a few seconds with a wall-clock summary: `strace -f -c -w -p <pid>`. The `-w` matters. Without it, strace sums system CPU time, and a call that blocks on a disk barely shows. With it, I see which calls dominate real elapsed time.

Say `fsync` tops the list at 3.6 milliseconds per call, once per request. I'd confirm with `strace -f -T -e trace=write,fsync -p <pid>`, which prints each call's duration, and see a `write` of one log line followed by an `fsync`. So the new library flushes the log to disk on every line.

I'd be careful with strace in production. It stops the process at each traced system call. In a test, tracing everything made a loop of `stat` calls 60 times slower, while tracing only `fsync` with `--seccomp-bpf` cost nothing measurable. For CPU-heavy problems I'd use `perf top` or `perf record -g` instead, which sample rather than stop the process. `perf trace` gives strace-like output with less overhead.

The fix is configuration: buffer the log and flush on an interval, or turn off per-line sync. That's a durability trade-off: you could lose the last second of logs in a crash, so I'd agree that with the service owner.”

</details>

## How it works and why

**On-CPU versus off-CPU.** A request's time is spent either running on a CPU (your code, the kernel on your behalf) or waiting: for disk, network, a lock, a timer. Profilers that sample the CPU, such as `perf top`, only see the first kind. If latency rose while CPU use fell, the extra time is off-CPU, and system call tracing is a direct way to find it.

**strace basics.** strace uses `ptrace` to stop the traced process at each system call entry and exit and print it.
- `-p PID` attaches to a running process; `-f` follows threads and children.
- `-T` shows the time spent in each call.
- `-c` prints a summary table instead of each call.
- `-w` makes that summary use **wall-clock time**. The man page says the default summary is **system time**: CPU time spent in the kernel. A call that sleeps waiting for a disk uses little CPU, so without `-w` it looks cheap.
- `-e trace=fsync,write` limits which calls are traced. `--seccomp-bpf` makes the kernel stop the process only for the traced calls, instead of every call, which removes most of the overhead for the rest.

**Overhead.** Each stop is two context switches to strace and back. For a process making many system calls, tracing everything slows it down enormously (60 times in the test below). Attach for seconds, not minutes, filter, and prefer an instance that's out of rotation.

**perf.** `perf top` and `perf record -g` sample where CPUs spend their time, with call stacks, at low overhead. They're the tool when CPU rises. `perf trace` is described in its man page as an “strace inspired tool”. It reads system call events through the kernel's perf event subsystem (tracepoints), so it doesn't stop the process at every call the way ptrace does, and `--summary` gives a per-call table. It needs a perf build that matches your kernel and enough privilege: root, or a lower `/proc/sys/kernel/perf_event_paranoid` setting (see perf_event_open(2)).

**fsync.** `fsync(fd)` asks the kernel to flush the file's data and metadata to the storage device and waits until the device reports completion. On a local SSD that can be a millisecond or more; on network-attached disks it can be more. Calling it per log line turns every request into a disk round trip.

The diagram is the decision flow. Blue is a question, green is a tool.

```mermaid
flowchart TD
  S["Latency up"] -->|"check CPU"| Q{"CPU up or down?"}
  Q -->|"up: on-CPU"| P["perf top / perf record -g<br/>find hot functions"]
  Q -->|"down or flat: off-CPU"| W["strace -f -c -w -p PID<br/>for a few seconds"]
  W -->|"one call dominates"| T["strace -f -T -e trace=CALL<br/>--seccomp-bpf -p PID"]
  T -->|"see pattern and caller"| F["Fix: batch, cache, async"]
  P -->|"hot path found"| F
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef tool fill:#dcfce7,stroke:#15803d,color:#14532d
  class S,Q q
  class P,W,T,F tool
```

## Worked example

Real measurements from a local test (Docker container, strace 6.13, ext4 on a WSL2 virtual disk). A Python script handles 300 “requests”, each writing a log line and calling `fsync`.

```text
$ python /s.py
300 requests in 1.06s
```

Default summary (system time). fsync looks like only 72 microseconds per call:

```text
$ strace -f -c python /s.py
% time     seconds  usecs/call     calls    errors syscall
------ ----------- ----------- --------- --------- ----------------
 56.50    0.021817          72       300           fsync
 25.92    0.010010          33       301           write
```

Wall-clock summary with `-w`. fsync is 91% of elapsed time, 3.6 ms per call:

```text
$ strace -f -c -w python /s.py
% time     seconds  usecs/call     calls    errors syscall
------ ----------- ----------- --------- --------- ----------------
 91.32    1.094282        3647       300           fsync
  3.28    0.039357         125       314           write
...
100.00    1.198254         951      1259        70 total
```

Per-call view showing the pattern:

```text
$ strace -f -T -e trace=write,fsync python /s.py
write(3, "request 0 ok\n", 13)          = 13 <0.000166>
fsync(3)                                = 0 <0.004417>
write(3, "request 1 ok\n", 13)          = 13 <0.000068>
fsync(3)                                = 0 <0.001788>
```

Overhead test: a loop of 200,000 `stat` calls.

```text
untraced:                                         0.29s
strace -f -c (all calls):                        18.05s
strace -f -c -e trace=fsync --seccomp-bpf:        0.28s
```

Tracing everything made the loop about 60 times slower. Tracing only a call it doesn't make, with seccomp filtering, cost nothing measurable. The container needed `--cap-add SYS_PTRACE` to run strace.

## What changes if…

**Follow-up:** “The service runs in a Kubernetes pod with a distroless image: no shell, no strace. How do you trace it?”

<details>
<summary>Answer</summary>

Use an **ephemeral debug container** that shares the pod's process namespace: `kubectl debug -it <pod> --image=<image with strace> --target=<container>`. From there you can see the target's processes and run `strace -p` against them, if the debug container has `SYS_PTRACE` and your cluster's security policy allows it. Alternatively, run strace or `perf trace` from the node as root against the container's host PID, which you find through the container runtime (`crictl inspect`). Both need elevated access, so do it through an approved break-glass path and record it.

**Common mistake:** attaching `strace -f -p` without filters to a busy production process and leaving it running. The process slows down massively while traced, which can turn a latency problem into an outage. Filter, use `--seccomp-bpf`, and attach for seconds.

</details>

## Practice and references

**Exercise:** Write a small program that writes a line and calls `fsync` 300 times. Run it under `strace -c`, then `strace -c -w`, and explain why the fsync line differs. Then change it to fsync once at the end and compare total time.

<details>
<summary>Answer key</summary>

Under `strace -c`, fsync shows a small time per call, because the default summary counts system CPU time, and a call waiting for the disk uses little CPU. Under `strace -c -w`, fsync dominates, because `-w` counts wall-clock time from call entry to exit. With a single fsync at the end, total run time drops from about a second to a few milliseconds on a typical disk. The lines are durable only after that final call, which is the durability trade-off to discuss. If you run it in Docker, add `--cap-add SYS_PTRACE`. Everything is local and free.

</details>

**References**

- Official: [strace(1)](https://man7.org/linux/man-pages/man1/strace.1.html) — Reading goal: learn `-c`, `-w`, `-T`, `-e trace=` and `--seccomp-bpf`.
- Official: [perf-trace(1)](https://man7.org/linux/man-pages/man1/perf-trace.1.html) — Reading goal: compare perf trace with strace and use `--summary`.
- Official: [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html) — Reading goal: understand what fsync waits for.
- Official: [Debug running pods with ephemeral containers](https://kubernetes.io/docs/tasks/debug/debug-application/debug-running-pod/) — Reading goal: attach a debug container that shares the target's process namespace.
- Study: [Brendan Gregg: Off-CPU analysis](https://www.brendangregg.com/offcpuanalysis.html) — Reading goal: understand why CPU profilers miss waiting time.

**Related:** [P-017 high load, low CPU](../02-practitioner/P-017-high-load-low-cpu.md) · [S-017 p99 spikes from CPU throttling](S-017-p99-latency-spikes-from-cpu-throttling.md)
