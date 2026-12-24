# S-051 · What is a container made of, once you take Docker away?

> “Suppose Docker didn't exist. Which kernel features would you need to build a container yourself, and what does each one give you? Then connect that to something practical: a Java service in a container with a 2 GB limit on a 64 GB host sizes itself for the whole host. And during a Docker upgrade, someone asks if all the containers will die. Explain both.”

**ID:** S-051 · **Band:** Senior · **Technology:** Docker · **Style:** Concept · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Architecture, Performance · **Also:** Linux · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **There's no “container” object in the kernel.** It's a process with namespaces, control groups (cgroups), a layered root filesystem and reduced privileges.
- **Namespaces limit what you see; cgroups limit what you use.** That distinction explains the Java question.
- **You can trace the runtime chain:** `dockerd` → `containerd` → shim → `runc` → process, and say who's still running afterwards.
- **You can inspect it from the host** with `/proc` and `/sys/fs/cgroup`, without Docker commands.
- **You use the mechanism to predict behaviour,** such as what a daemon upgrade does.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A container is a normal process that the kernel treats in a special way. I'd need four things.

Namespaces control what the process can see: its own process IDs, network interfaces, mounts, host name and so on. Control groups control what it can use: memory, CPU time, number of processes. A root filesystem, usually OverlayFS, stacks read-only image layers with a writable layer on top. And privilege reduction: a smaller set of capabilities, a seccomp filter for system calls, and AppArmor or SELinux.

`runc` puts those together from a configuration file, starts the process, and exits. `containerd` manages images and lifecycles, with a shim per container as the parent. `dockerd` adds the API, networks, volumes and builds.

For the Java service: memory limits are cgroup limits, and there's no memory namespace. So `/proc/meminfo` in the container still shows the host's 64 GB. A runtime that reads that file sizes its heap for the host, goes over 2 GB, and is killed. Modern JVMs read the cgroup files instead. So I'd check the Java version and set the heap as a percentage of the container's memory. The same applies to anything that counts CPUs to choose a thread count.

For the upgrade: by default, stopping the daemon also shuts down running containers. If `live-restore` is enabled, they keep running, because the daemon isn't their parent; the shim is. But live restore has limits: it's supported for patch releases, not major upgrades, and it covers standalone containers, not Swarm services. So for anything bigger, I'd drain the host first.”

</details>

## How it works and why

**Namespaces: what the process can see.**

| Namespace | Isolates | You notice it when |
| --- | --- | --- |
| PID | Process IDs | Your app is PID 1 inside, 283415 outside |
| Network | Interfaces, routes, ports | Two containers both listen on 8000 |
| Mount | Mounted filesystems | Each container has its own `/` |
| UTS | Host name | `hostname` shows the container ID |
| IPC | Shared memory, message queues | Shared-memory tools need `--ipc` |
| Cgroup | The view of the cgroup tree | `/proc/self/cgroup` shows `/` |
| User | User and group IDs | **Not used by default**: root inside is root outside |

The last row matters most for security. Without user-namespace remapping or rootless mode, user ID 0 in the container is user ID 0 to the kernel. It's restricted only by capabilities, seccomp and mount isolation.

**Cgroups: what the process can use.** Each flag becomes a value in a file. `--memory` sets `memory.max`; exceeding it leads to an out-of-memory (OOM) kill. `--cpus` sets `cpu.max`; exceeding it means waiting. `--pids-limit` sets `pids.max`; exceeding it makes `fork` fail.

**Filesystem.** OverlayFS merges the image layers (`lowerdir`, read-only) and the container's layer (`upperdir`). Writing to an image file first copies the *whole* file up. Deleting one creates a “whiteout” marker.

**The runtime chain.** Read it left to right. Purple is management. `runc` (dashed) is there only at start. Green is what stays with your application.

```mermaid
flowchart LR
  CLI["docker CLI"] -->|"HTTP API over a Unix socket"| DD["dockerd<br/>API, networks, volumes"]
  DD -->|"gRPC"| CD["containerd<br/>images, lifecycle"]
  CD -->|"starts one per container"| SH["containerd-shim<br/>parent, holds I/O and exit code"]
  SH -->|"calls once"| RC["runc<br/>reads the OCI config, then exits"]
  RC -.->|"clone, mount, limits, drop caps, exec"| P["your process<br/>PID 1 inside"]
  SH -->|"parent of"| P
  NS["namespaces:<br/>what it sees"] -->|"apply to"| P
  CG["cgroups:<br/>what it uses"] -->|"apply to"| P
  FS["OverlayFS:<br/>its files"] -->|"root of"| P
  SC["capabilities, seccomp, AppArmor:<br/>what it may do"] -->|"apply to"| P
  classDef ctl fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef once fill:#fef3c7,stroke:#d97706,color:#78350f,stroke-dasharray:4
  classDef live fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef kern fill:#dbeafe,stroke:#2563eb,color:#172554
  class CLI,DD,CD ctl
  class RC once
  class SH,P live
  class NS,CG,FS,SC kern
```

OCI is the Open Container Initiative. Its runtime specification defines the configuration `runc` reads. That's why you can swap `runc` for a runtime with stronger isolation, such as one that starts a small virtual machine, without changing your images. It's also why images built with Docker run on Kubernetes nodes that have `containerd` but no Docker at all.

## Worked example

Real runs on Docker Engine 29.1.3, containerd 2.2.1, runc 1.3.4, cgroup v2, on a 16-CPU host.

**Compare namespaces.** `n1` is a normal container with limits. `n2` was started with `--network container:n1`:

```text
$ for t in pid net mnt uts ipc cgroup user time; do ... readlink /proc/<pid>/ns/$t ...; done
pid    host=4026532222 n1=4026532236 n2=4026532312
net    host=4026531840 n1=4026532238 n2=4026532238     <- n1 and n2 share one
mnt    host=4026532220 n1=4026532230 n2=4026532296
uts    host=4026532221 n1=4026532234 n2=4026532305
ipc    host=4026532208 n1=4026532235 n2=4026532309
cgroup host=4026531835 n1=4026532237 n2=4026532313
user   host=4026531837 n1=4026531837 n2=4026531837     <- same as the host
time   host=4026531834 n1=4026531834 n2=4026531834     <- same as the host
```

Sharing a network namespace is exactly how the containers in a Kubernetes Pod reach each other on `localhost`.

**From flags to files.** With `--memory 128m --cpus 0.5 --pids-limit 50`:

```text
$ cat /sys/fs/cgroup/system.slice/docker-<id>.scope/{memory.max,cpu.max,pids.max}
134217728
50000 100000
50
```

**The Java problem in three lines.** From inside that same container:

```text
$ docker exec n1 sh -c 'grep MemTotal /proc/meminfo; nproc; cat /sys/fs/cgroup/memory.max'
MemTotal:       12058816 kB        <- the host's memory
16                                 <- the host's CPUs, though the limit is 0.5
134217728                          <- the real limit
```

**What remains after start:**

```text
$ ps -eo pid,ppid,comm            # container process and its parent
 272846       1 containerd-shim
 272964  272846 python
$ ps -eo comm | grep -xc runc
0
```

**A hand-made “container”,** without Docker or root, using only namespaces:

```text
$ unshare --user --map-root-user --pid --fork --mount-proc --uts \
    sh -c 'hostname tiny; hostname; id -u; ps -o pid,comm'
tiny
0
    PID COMMAND
      1 sh
      5 ps
```

It has its own process list, its own host name and a user ID 0 that's only valid inside. It lacks an image, a network and limits.

## What changes if…

**Follow-up:** “So should we turn on user namespaces everywhere, so root inside isn't root outside?”

<details>
<summary>Worked answer</summary>

It's one of the strongest single improvements, but it's not free. There are two ways:

| | `userns-remap` | Rootless mode |
| --- | --- | --- |
| Daemon runs as | Root | An ordinary user |
| Container root becomes | A high, unprivileged ID | An ID in that user's range |
| Helps against | Container escapes | Escapes, and flaws in the daemon |

What to test first:
- **File ownership.** Existing volumes and bind mounts are owned by the old IDs.
- **Features that conflict,** such as `--privileged` or sharing the host's network or PID namespace.
- **The image store.** Docker's documentation says the containerd image store isn't available with `userns-remap`, and existing images become hidden after switching.

I'd start with build machines and hosts that run less-trusted code, where the benefit is greatest. Everywhere else, I'd first make processes non-root *inside* the container, which gives much of the benefit with little work.

**Common mistake:** assuming a namespace is a security boundary equal to a virtual machine. All containers still call the same kernel, so a kernel flaw can cross every namespace.

</details>

## Practice and references

**Exercise:** On a Linux host with cgroup v2, run `docker run -d --name x --memory 100m alpine:3.22 sleep 600`. Without using `docker inspect` for anything except the process ID, find: (1) its memory limit, (2) whether it shares the host's user namespace, and (3) its process ID as seen inside.

<details>
<summary>Answer key</summary>

```bash
P=$(docker inspect -f '{{.State.Pid}}' x)
cat "/sys/fs/cgroup$(cut -d: -f3 /proc/$P/cgroup)/memory.max"     # 104857600
sudo readlink /proc/$P/ns/user /proc/self/ns/user                 # identical: shared
grep NSpid /proc/$P/status                                        # NSpid: <host PID> 1
```

`NSpid` lists the ID in each nested PID namespace, outermost first. You need root, or the same user, to read another process's namespace links. Clean up with `docker rm -f x`.

</details>

**References**

- Official: [namespaces(7)](https://man7.org/linux/man-pages/man7/namespaces.7.html) — Reading goal: know the list of namespaces and what each isolates.
- Official: [Control Group v2](https://docs.kernel.org/admin-guide/cgroup-v2.html) — Reading goal: read `memory.max`, `cpu.max` and `pids.max`.
- Official: [Alternative container runtimes](https://docs.docker.com/engine/daemon/alternative-runtimes/) — Reading goal: see how containerd, shims and runc fit together.
- Official: [Live restore](https://docs.docker.com/engine/daemon/live-restore/) — Reading goal: learn its limits during upgrades.
- Study: [OCI runtime specification: lifecycle](https://github.com/opencontainers/runtime-spec/blob/main/runtime.md) — Reading goal: follow the create, start, kill and delete steps a runtime must implement.

**Related:** [F-051 what happens in `docker run`](../01-foundations/F-051-docker-architecture-and-container-lifecycle.md) · [S-017 CPU throttling](S-017-p99-latency-spikes-from-cpu-throttling.md) · [S-052 hardening containers](S-052-docker-container-hardening-socket-and-root.md)
