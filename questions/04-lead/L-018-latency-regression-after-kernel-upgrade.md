# L-018 · p99 latency regressed after a fleet kernel upgrade

> “We rolled a new base image with a newer kernel line to 30% of the fleet over two days. Then the payments API's p99 latency went from 80 ms to 115 ms, only on upgraded hosts. Nothing else changed, as far as anyone knows. You're the incident lead. How do you handle the next hour, and how do you find the cause without guessing?”

**ID:** L-018 · **Band:** Lead · **Technology:** Linux · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Performance, Reliability · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You **stop and stabilise first**:
  - pause the rollout;
  - shift traffic away from, or replace, upgraded hosts with the previous image;
  - agree a rollback decision quickly. You don't debug in production while customers wait.
- You confirm the correlation with data: upgraded versus not-upgraded hosts, same instance type, same traffic mix.
- You find the cause with **controlled comparison**, not guesses:
  - an A/B on identical hardware;
  - diffs of the kernel command line, `sysctl` values and CPU vulnerability mitigations;
  - profiling with `perf` on both;
  - bisecting image changes.
- You know the usual suspects between kernel lines:
  - scheduler changes (the fair class moved to EEVDF from Linux 6.6);
  - security mitigations;
  - changed defaults (sysctls, I/O scheduler, transparent huge pages);
  - drivers;
  - and other image changes that rode along with the kernel.
- You fix the process: canary gates on latency SLOs, longer bake time for kernel changes, and a performance test in the image pipeline.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Hour one is about customers, not root cause.
- Pause the rollout.
- Confirm the regression is on upgraded hosts only, by comparing p99 by image ID on the same instance type.
- If it holds, roll those hosts back to the previous image through the normal instance refresh, or shift weight to old hosts while that happens.
- Tell the payments team and stakeholders what we're doing and when to expect an update.

Once p99 is back to baseline, we investigate calmly.

I'd set up an A/B: two hosts of the same type, one on each image, behind a test load balancer, with the same replayed or synthetic load. Then compare systematically:
- `uname -r` and `/proc/cmdline`;
- a diff of `sysctl -a`;
- `/sys/devices/system/cpu/vulnerabilities`, which shows which CPU mitigations are active;
- the I/O scheduler, transparent huge pages, and CPU frequency settings;
- the full package diff of the two images, because the kernel is rarely the only change.

Then `perf record` on both under the same load, and compare where CPU time goes; `perf diff` makes that quick. If nothing stands out, I'd bisect: the new image with the old kernel, the old image with the new kernel.

Likely areas between kernel lines: the scheduler's fair class moved from CFS to EEVDF starting in 6.6, which changes how latency-sensitive tasks get time; new or changed CPU mitigations; and changed defaults.

The fix might be a tunable, an application change, or staying on the older kernel line until a fix lands. Finally, I'd make kernel changes go through a canary with an automatic p99 gate and a longer bake time.”

</details>

## How it works and why

**Stabilise first.** The rollout already gave you a control group: hosts on the old image. If the regression is limited to new-image hosts, rolling them back is low-risk and quick. Root-cause work can then happen on a test pair without customer impact. Decide the rollback trigger in the first 15 minutes, not after an hour of debugging.

**Confirm the correlation.** Split latency by image ID or kernel version, and by instance type and Availability Zone, so you don't mistake a hardware or traffic difference for a kernel one. If only one instance family regresses, look at drivers or CPU-specific mitigations.

**Controlled comparison.** Things to diff between an old and a new host:
- **Kernel and boot parameters:** `uname -r`, `/proc/cmdline` (for example a changed `mitigations=` setting).
- **Tunables:** `sysctl -a`, the I/O scheduler (`/sys/block/*/queue/scheduler`), transparent huge pages (`/sys/kernel/mm/transparent_hugepage/enabled`), CPU frequency governor where exposed.
- **CPU vulnerability mitigations:** `/sys/devices/system/cpu/vulnerabilities/*` lists each known issue and the mitigation in use. New kernels add mitigations, some with measurable overhead for system-call-heavy workloads. The `mitigations=` boot parameter controls optional mitigations as a set; turning them off is a security decision, not a performance tweak.
- **Packages:** the whole image package list. A new glibc, OpenSSL or runtime often rides along with a kernel change.

**Scheduler change.** The Linux kernel began moving its fair scheduling class from CFS to EEVDF (Earliest Eligible Virtual Deadline First) in version 6.6. EEVDF picks the eligible task with the earliest virtual deadline, which lets tasks with shorter time slices run sooner. For many services that's neutral or better, but thread-heavy services tuned for CFS behaviour can see different tail latency. Treat it as one hypothesis to test, not the default answer.

**Profiling.** `perf record -g` under the same load on both hosts, then `perf report` or `perf diff`, shows which functions gained CPU time: more time in kernel entry and exit points at mitigations; more time in scheduler functions or more context switches points at scheduling; more time in locks points at the application's own concurrency.

**Process fix.**
- Canary new images to a small share of hosts.
- Gate promotion on service-level indicators such as p99 latency, not just health checks.
- Give kernel changes a longer bake time.
- Add a standard load test to the image pipeline ([L-019](L-019-golden-image-pipeline-and-cis-hardening.md)).

The diagram shows the incident path. Red is stabilisation, blue is investigation, green is the fix.

```mermaid
flowchart LR
  A["p99 up on new-image hosts"] -->|"minute 0-15"| B["Pause rollout,<br/>confirm by image ID"]
  B -->|"decide"| C["Roll back new-image hosts"]
  C -->|"customers OK"| D["A/B pair, same type,<br/>same load"]
  D -->|"diff cmdline, sysctl,<br/>mitigations, packages"| E["perf record / perf diff"]
  E -->|"still unclear"| F["Bisect: new image + old kernel,<br/>old image + new kernel"]
  E -->|"cause found"| G["Fix: tunable, app change,<br/>or pin kernel line"]
  F --> G
  G -->|"prevent"| H["Canary with p99 gate,<br/>image load test"]
  classDef red fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef blue fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef green fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,B,C red
  class D,E,F blue
  class G,H green
```

## Worked example

**Collecting a comparable snapshot from each host** (run on both; diff the files):

```text
$ { uname -r; cat /proc/cmdline; } > host.txt
$ sysctl -a 2>/dev/null | sort > sysctl.txt
$ grep -H . /sys/devices/system/cpu/vulnerabilities/* > vulns.txt
$ cat /sys/kernel/mm/transparent_hugepage/enabled /sys/block/*/queue/scheduler > tunables.txt
$ rpm -qa | sort > packages.txt          # or dpkg -l on Debian-based images
$ diff old/sysctl.txt new/sysctl.txt
```

What the vulnerabilities file looks like. Real output from a test machine (Linux 6.6 on WSL2), trimmed:

```text
meltdown:Not affected
spectre_v1:Mitigation: usercopy/swapgs barriers and __user pointer sanitization
spectre_v2:Mitigation: Enhanced / Automatic IBRS; IBPB: conditional; RSB filling; PBRSB-eIBRS: SW sequence; BHI: BHI_DIS_S
retbleed:Mitigation: Enhanced IBRS
reg_file_data_sampling:Mitigation: Clear Register File
spec_store_bypass:Mitigation: Speculative Store Bypass disabled via prctl
```

A line that says “Vulnerable” on the old host and “Mitigation: …” on the new one, for an issue that applies to your CPU, is a candidate for extra overhead.

**Profiling both hosts under the same load** (illustrative output):

```text
$ sudo perf record -F 99 -a -g -- sleep 60      # on each host, during the load test
$ sudo perf diff old/perf.data new/perf.data | head
# Baseline    Delta Abs  Symbol
     4.12%      +2.85%  [k] entry_SYSCALL_64
     1.03%      +1.10%  [k] __schedule
```

Here kernel entry time and scheduling both grew. The next steps:
- count system calls per request (`strace -c` on one process, briefly, see [S-019](../03-senior/S-019-find-a-slow-syscall-with-strace-and-perf.md));
- compare context switches with `pidstat -w` or `perf stat -e context-switches`.

**Bisect matrix (illustrative):**

| Image | Kernel | p99 |
| --- | --- | --- |
| old | old | 80 ms |
| old | new | 113 ms |
| new | old | 82 ms |
| new | new | 115 ms |

The kernel is the cause, not other image changes. The team then tested tunables and the application's thread-pool size on the new kernel before deciding whether to pin the old kernel line temporarily.

## What changes if…

**Follow-up:** “The cause is new CPU vulnerability mitigations in the new kernel. An engineer proposes booting with `mitigations=off` to get the latency back. What do you decide?”

<details>
<summary>Answer</summary>

Not as a blanket fix. Mitigations protect against data leaking between processes, containers or tenants on the same CPU. Turning them off is a security decision, and it needs the security team and a threat model. A dedicated single-tenant host running one trusted service has a different risk from shared nodes running many teams' containers.

Look first at cheaper options:
- reduce system calls per request (batching, fewer small writes);
- use instance types whose CPUs aren't affected or have hardware mitigations;
- add capacity to absorb the overhead.

If a narrow exception is approved for a specific isolated workload, document it, scope it to those hosts, and review it.

**Common mistake:** applying a fleet-wide boot parameter to fix one service's latency. You trade a visible performance problem for an invisible security one everywhere.

</details>

## Practice and references

**Exercise:** On any Linux machine or container host, capture `uname -r`, `/proc/cmdline`, `sysctl -a`, the CPU vulnerabilities directory and the transparent huge pages setting into files. Explain what each would tell you when comparing two kernels.

<details>
<summary>Answer key</summary>

- `uname -r`: the exact kernel build.
- `/proc/cmdline`: boot parameters, including any `mitigations=` or scheduler options.
- `sysctl -a`: runtime tunables whose defaults can change between kernels (networking buffers, VM settings).
- `/sys/devices/system/cpu/vulnerabilities/*`: each hardware vulnerability and the mitigation in use, which can change cost per system call or context switch.
- Transparent huge pages: `always`, `madvise` or `never` change memory behaviour and latency for some workloads.

Diffing these between hosts is the cheapest first step, and it often finds the change. Reading these files is free and safe.

</details>

**References**

- Official: [EEVDF Scheduler](https://docs.kernel.org/scheduler/sched-eevdf.html) — Reading goal: understand the scheduler change that began in Linux 6.6.
- Official: [Hardware vulnerabilities](https://docs.kernel.org/admin-guide/hw-vuln/index.html) — Reading goal: read what each mitigation protects against.
- Official: [Kernel command-line parameters](https://docs.kernel.org/admin-guide/kernel-parameters.html) — Reading goal: see what `mitigations=` controls.
- Official: [Transparent Hugepage Support](https://docs.kernel.org/admin-guide/mm/transhuge.html) — Reading goal: compare `always`, `madvise` and `never`.
- Official: [perf-diff(1)](https://man7.org/linux/man-pages/man1/perf-diff.1.html) — Reading goal: compare two profiles.
- Study: [Brendan Gregg: Linux performance](https://www.brendangregg.com/linuxperf.html) — Reading goal: choose tools for each resource when comparing hosts.

**Related:** [S-019 find the slow system call](../03-senior/S-019-find-a-slow-syscall-with-strace-and-perf.md) · [S-017 p99 spikes from CPU throttling](../03-senior/S-017-p99-latency-spikes-from-cpu-throttling.md) · [L-017 fleet OS end of life](L-017-fleet-os-end-of-life-decision.md)
