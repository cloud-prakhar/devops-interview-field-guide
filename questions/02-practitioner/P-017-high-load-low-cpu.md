# P-017 · Load average is 40 but the CPUs are idle

> “A 4-vCPU database host alerts with a load average of 40. `top` shows CPU about 85% idle, and queries are slow. What does that load number mean here, and how do you find the cause?”

**ID:** P-017 · **Band:** Practitioner · **Technology:** Linux · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Performance, Reliability · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know Linux **load average counts tasks waiting for disk I/O (state D)** as well as runnable tasks, so a high load with idle CPUs points at **I/O or another blocking wait**, not CPU.
- You confirm with the right tools:
  - `vmstat` (`b` and `wa` columns);
  - `ps` for processes in **D** state, and their kernel wait channel;
  - `iostat -x` for device latency and queueing;
  - pressure stall information in `/proc/pressure/io`.
- You find **which process and which device**, then why: a noisy job, a saturated or throttled volume, or a hung network filesystem.
- You know cloud-specific causes, such as an **EBS (Elastic Block Store) volume hitting its IOPS (input/output operations per second) or throughput limit**, or running out of burst credits.
- You fix the cause and add a **signal that would have caught it**, for example volume latency or I/O pressure, not just load.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“On Linux, load average isn't just CPU demand. It counts tasks that are runnable and tasks in uninterruptible sleep, state D, which usually means waiting for disk I/O. So load 40 with idle CPUs says about 40 tasks are waiting, probably on storage.

I'd confirm with `vmstat 1`: a high `b` column (processes blocked waiting for I/O) and a high `wa` percentage. Then `ps -eo state,pid,wchan:32,comm | awk '$1=="D"'` lists the D-state processes and the kernel function they're sleeping in. That tells me whether they're waiting on a block device or on something like NFS (Network File System). `iostat -x 1` shows which device: high `r_await` and `w_await` and a large `aqu-sz` mean requests are queuing. `pidstat -d 1` shows which processes are doing the I/O.

Typical causes are a batch job or backup flooding the same volume, a volume at its provisioned IOPS or throughput limit, a gp2 volume that's used up its burst credits, or a hung network mount. On AWS I'd check the volume's CloudWatch metrics: `VolumeQueueLength`, and on Nitro instances `VolumeIOPSExceededCheck` and `VolumeThroughputExceededCheck`, or `BurstBalance` for gp2.

The fix depends on the cause: move or throttle the noisy job, raise the volume's IOPS or throughput (gp3 lets you set those independently of size), or fix the network mount. Then alert on I/O latency or pressure, because load on its own doesn't say what's wrong.”

</details>

## How it works and why

**What load average counts.** The `proc_loadavg(5)` page defines the three numbers as the count of jobs “in the run queue (state R) or waiting for disk I/O (state D)”, averaged over 1, 5 and 15 minutes. So on Linux, unlike some other systems, load mixes CPU demand and blocking waits. A 4-vCPU host with load 40 and idle CPUs has about 36 tasks waiting for something other than a CPU.

**Process states.** `ps` shows `R` for running or runnable, `S` for interruptible sleep, and `D` for **uninterruptible sleep (usually I/O)**. A task in D state generally can't be interrupted by signals, even SIGKILL, until the operation finishes or fails. That's why a hung NFS server can leave processes stuck that `kill -9` doesn't remove.

**Reading the tools.**

| Tool | What to look at | Meaning |
| --- | --- | --- |
| `vmstat 1` | `b` and `wa` | Processes blocked waiting for I/O; share of time CPUs are idle while I/O is outstanding |
| `ps -eo state,pid,wchan:32,comm` | `D` rows and `WCHAN` | Who is stuck, and in which kernel function |
| `iostat -x 1` | `r_await`, `w_await`, `aqu-sz`, `%util` | Average latency including queueing, queue depth, busy time |
| `pidstat -d 1` | `kB_rd/s`, `kB_wr/s`, `iodelay` | Which processes do the I/O and how long they wait |
| `/proc/pressure/io` | `some` and `full` averages | Share of time some or all tasks were stalled on I/O |

Notes:
- `%util` near 100% means saturation for devices that serve one request at a time. The `iostat(1)` page warns it doesn't show the limit for devices that serve requests in parallel, such as modern SSDs (solid-state drives). Latency (`await`) and queue size are better signals there.
- `wa` is a kind of idle time: it says CPUs had nothing to do while I/O was pending, not that the CPU is busy.

**Common causes.**
- **A noisy neighbour on the same volume**: a backup, log compression or reindex.
- **Hitting the volume's limits.** gp3 has a baseline of 3,000 IOPS and 125 MiB/s that you can raise independently. gp2 performance depends on size, with burst credits for small volumes.
- **Instance-level limits**: each EBS-optimized instance type has its own maximum EBS bandwidth, IOPS and throughput, which can be lower than the sum of its volumes.
- **Network filesystems**: a slow or unreachable NFS or SMB server leaves clients in D state.
- **Memory pressure** that causes heavy swapping or page-cache thrashing, which shows as I/O too.

The diagram traces the investigation. Blue is a measurement, red a cause, green a fix.

```mermaid
flowchart TD
  L["Load 40, CPU 85% idle"] -->|"vmstat 1"| V{"High b and wa?"}
  V -->|"no: check r column"| R["Runnable tasks: CPU limits<br/>or steal time (st)"]
  V -->|"yes"| P["ps: D-state tasks and WCHAN"]
  P -->|"block device"| I["iostat -x: await and aqu-sz high<br/>pidstat -d: who does I/O"]
  P -->|"nfs or rpc wait"| N["Network filesystem stalled"]
  I -->|"one heavy job"| J["Noisy job"]
  I -->|"steady demand at limit"| E["Volume IOPS or throughput limit<br/>VolumeIOPSExceededCheck"]
  J -->|"reschedule, ionice, separate volume"| F["Latency back to normal"]
  E -->|"raise gp3 IOPS or throughput"| F
  N -->|"fix server or mount options"| F
  classDef m fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class L,V,P,I m
  class R,N,J,E bad
  class F ok
```

## Worked example

Illustrative output from the host during the incident (field names are real; values are made up):

```text
$ cat /proc/loadavg
40.12 31.87 18.44 3/812 220431

$ vmstat 1 3
procs -----------memory---------- ---swap-- -----io---- -system-- -------cpu-------
 r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st gu
 2 37      0 412880  20140 9812344    0    0  1460 98120 5120 6011  6  3 12 79  0  0
 1 38      0 410112  20140 9813020    0    0  1388 97004 4988 5870  5  3 11 81  0  0

$ ps -eo state,pid,wchan:32,comm | awk '$1=="D"' | head -4
D    1932 io_schedule                      postgres
D    1940 io_schedule                      postgres
D   18211 io_schedule                      pg_dump
D   18215 io_schedule                      gzip

$ iostat -x nvme1n1 1 2     # selected columns
Device    r/s     w/s   rkB/s     wkB/s  r_await w_await aqu-sz  %util
nvme1n1  95.0  3010.0  1520.0  98040.0    48.20   61.70  190.4  100.0

$ pidstat -d 1 1 | sort -k6 -n | tail -3
08:41:02  1000  18215  0.00  81230.00  0.00  412  gzip
```

What it says:
- 37 to 38 processes are blocked on I/O, and the CPUs spend about 80% of their time waiting.
- The database and a `pg_dump | gzip` backup are all in `io_schedule` on `nvme1n1`.
- The backup's `gzip` writes about 80 MB/s to the same volume as the database. Writes wait about 62 ms and the queue is about 190 deep.

CloudWatch for that volume (a gp3 provisioned at the 3,000 IOPS baseline and 125 MiB/s) shows `VolumeIOPSExceededCheck` = 1 during the backup window.

Fix in the moment: pause the backup. Lasting fixes:
- write backups to a different volume or stream them straight to object storage;
- schedule them off-peak. `ionice -c3` (idle class) helps only where the I/O scheduler supports priorities: the kernel documentation lists BFQ and mq-deadline, and many NVMe devices use `none`;
- raise the database volume's provisioned IOPS if normal demand is close to the limit;
- alert on volume latency and `VolumeIOPSExceededCheck`, not on load average.

## What changes if…

**Follow-up:** “Several processes are stuck in D state for 20 minutes; `kill -9` does nothing and `iostat` shows the local disks idle. What now?”

<details>
<summary>Answer</summary>

Look at where they're waiting. `ps -o wchan` (and, as root, `/proc/<pid>/stack`) will often show NFS or RPC (remote procedure call) functions, and `mount` or `findmnt -t nfs,nfs4` lists the network mounts. If the NFS server or the network path is down, the processes wait for the mount to come back; a `hard` mount (the default) retries indefinitely by design. Restore the server or network path first. If you must free the clients, a forced or lazy unmount (`umount -f` or `umount -l`) can help, but some processes may still need a reboot. Longer term, monitor the NFS server and the network path, and choose mount options deliberately for each workload.

**Common mistake:** rebooting the database host or adding CPUs because “load is high”. Load counted the blocked tasks; the problem is somewhere they're waiting, and more CPUs change nothing.

</details>

## Practice and references

**Exercise:** On a Linux machine or VM you control, run `vmstat 1` and `cat /proc/pressure/io` (on kernels with pressure stall information enabled), then generate disk load with `dd if=/dev/zero of=./big bs=1M count=2000 oflag=direct` in another terminal. Watch the `b`, `wa` and `bo` columns and the `some`/`full` pressure averages. Explain what moves and why. Delete `./big` afterwards.

<details>
<summary>Answer key</summary>

On a slow or shared disk, `bo` (blocks written out) rises, `b` shows one or more processes blocked on I/O, `wa` rises, and the `some` (and possibly `full`) I/O pressure averages go up, while `us` stays low. On a fast NVMe disk or inside some virtual machines and WSL (Windows Subsystem for Linux), the effect may be tiny, because the write finishes faster than `vmstat` samples or the hypervisor hides it. That is itself a lesson: the same command produces load only when the device can't keep up. Nothing here needs the cloud; removing the file cleans up.

</details>

**References**

- Official: [proc_loadavg(5) — Linux manual page](https://man7.org/linux/man-pages/man5/proc_loadavg.5.html) — Reading goal: read the definition of load average, including state D.
- Official: [vmstat(8) — Linux manual page](https://man7.org/linux/man-pages/man8/vmstat.8.html) — Reading goal: interpret `r`, `b`, `wa` and `st`.
- Official: [iostat(1) — Linux manual page](https://man7.org/linux/man-pages/man1/iostat.1.html) — Reading goal: understand `await`, `aqu-sz` and the limits of `%util`.
- Official: [PSI — Pressure Stall Information](https://docs.kernel.org/accounting/psi.html) — Reading goal: use `/proc/pressure/io` for “some” and “full” stall time.
- Official: [Amazon EBS General Purpose SSD volumes](https://docs.aws.amazon.com/ebs/latest/userguide/general-purpose.html) — Reading goal: compare gp3 baseline IOPS and throughput with gp2 burst credits.
- Official: [Block io priorities](https://docs.kernel.org/block/ioprio.html) — Reading goal: see which I/O schedulers honour `ionice` classes.
- Official: [Amazon CloudWatch metrics for Amazon EBS](https://docs.aws.amazon.com/ebs/latest/userguide/using_cloudwatch_ebs.html) — Reading goal: find `VolumeQueueLength`, `VolumeIOPSExceededCheck` and `BurstBalance`.
- Study: [Linux Load Averages: Solving the Mystery](https://www.brendangregg.com/blog/2017-08-08/linux-load-averages.html) — Reading goal: learn why Linux counts uninterruptible tasks in load.

**Related:** [F-009 choose EC2 storage](../01-foundations/F-009-choose-ec2-storage.md) · [F-020 disk full, but du can't find the files](../01-foundations/F-020-disk-full-but-du-disagrees.md)
