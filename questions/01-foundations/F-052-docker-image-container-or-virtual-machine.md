# F-052 · Image, container or virtual machine: which one do you need?

> “A teammate says, ‘a container is just a lightweight VM, and an image is basically the same thing.’ How would you correct them? And then: we have a small Python API, and an old vendor product that ships its own kernel module. Which of those would you put in a container?”

**ID:** F-052 · **Band:** Foundations · **Technology:** Docker · **Style:** Decision · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Architecture, Performance · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **An image is a read-only package; a container is a running instance of it.** Many containers can share one image.
- **Containers share the host's kernel. A virtual machine (VM) boots its own.** Every other difference follows from this one.
- **You apply it to a decision:** the API goes in a container; the product with a kernel module needs a VM.
- **You're honest about isolation.** A shared kernel is a weaker boundary than a VM, not no boundary at all.
- **You don't treat it as either/or.** Containers very often run on VMs.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“An image is a read-only template: the application, its libraries and some settings, stored as layers. A container is what you get when you run an image: a process, plus a thin writable layer of its own. One image can start fifty containers, a bit like one program file being opened fifty times.

A virtual machine is different. It has virtual hardware and boots a complete operating system with its own kernel. A container doesn't boot anything. It's a normal process on the host that's been given its own view of files, processes and network, and it uses the host's kernel. That's why it starts in well under a second and takes megabytes rather than gigabytes, and also why its isolation is weaker: a kernel bug can affect everyone on that host.

For your two cases: the Python API is a great fit for a container. It needs an interpreter and some libraries, and we get the same package in testing and production. The vendor product needs its own kernel module. A container can't bring a kernel, and loading modules into the shared host kernel would affect every other workload, so I'd run that in a VM.

And they work together. In the cloud, our containers will most likely run on VMs anyway: the VM separates us from other customers, and containers package the applications inside it.”

</details>

## How it works and why

**Compared side by side.**

| | Image | Container | Virtual machine |
| --- | --- | --- | --- |
| What it is | Read-only layers plus settings | A running (or stopped) process with a writable layer | An emulated computer with a full operating system |
| Kernel | None | The host's | Its own |
| Starts in | Doesn't run | Well under a second to a few seconds | Usually tens of seconds or more |
| Typical size | Megabytes to about a gigabyte | Only what it writes | Gigabytes |
| Isolation | — | Linux namespaces and control groups (cgroups) | Hypervisor and separate kernel |
| Good for | Shipping software | Services, jobs, build steps | Different kernels, strong separation, legacy systems |

**Layers and sharing.** Each build step that changes files adds a layer. Layers are read-only and shared, so ten containers from one 118 MB image don't use 1.18 GB. Each container adds only the files it creates or changes. When a container changes a file that came from the image, the file is copied into its own layer first. This is called copy-on-write, and it's why one container's changes never affect another.

**“But my container says Debian!”** The image contains Debian's *files*: its package manager, shell and libraries. It doesn't contain a running Debian kernel. On Windows and macOS, Docker Desktop runs a small Linux VM, and Linux containers share that VM's kernel.

The diagram shows where the kernel sits. Red boxes are kernels: one for all the containers, but one per VM.

```mermaid
flowchart TB
  subgraph CT["Containers"]
    IMG["Image<br/>read-only layers"] -->|"docker run"| C1["Container A<br/>process + writable layer"]
    IMG -->|"docker run"| C2["Container B<br/>process + writable layer"]
    C1 -->|"system calls"| K1["One shared host kernel"]
    C2 -->|"system calls"| K1
  end
  subgraph VM["Virtual machines"]
    V1["App + libraries"] -->|"system calls"| G1["Guest kernel 1"]
    V2["App + libraries"] -->|"system calls"| G2["Guest kernel 2"]
    G1 -->|"virtual hardware"| H["Hypervisor"]
    G2 -->|"virtual hardware"| H
  end
  classDef img fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef app fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef kern fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef hyp fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class IMG img
  class C1,C2,V1,V2 app
  class K1,G1,G2 kern
  class H hyp
```

**How to decide.** Ask three questions:

1. Does it need a different kernel, kernel modules or a different operating system family? If yes, use a VM.
2. Do you run code you don't trust, such as customers' code? Then a shared kernel alone isn't enough. Use VMs, or a runtime that adds a VM-like boundary.
3. Otherwise, is it an ordinary service or job? Use a container.

## Worked example

Real run on Docker Engine 29.1.3 on a Linux host (here, Windows Subsystem for Linux).

**Every container reports the host's kernel, whatever its image:**

```text
$ uname -r
6.6.87.2-microsoft-standard-WSL2
$ docker run --rm alpine:3.22 uname -r
6.6.87.2-microsoft-standard-WSL2
$ docker run --rm python:3.13-slim uname -r
6.6.87.2-microsoft-standard-WSL2
```

**Three containers, one image.** I wrote 5 MB in the second one and deleted a file that came from the image:

```text
$ docker exec c52-2 dd if=/dev/zero of=/tmp/x bs=1M count=5
$ docker exec c52-2 rm /etc/debian_version
$ docker ps -s --format 'table {{.Names}}\t{{.Image}}\t{{.Size}}'
NAMES     IMAGE              SIZE
c52-3     python:3.13-slim   0B (virtual 118MB)
c52-2     python:3.13-slim   5.24MB (virtual 124MB)
c52-1     python:3.13-slim   0B (virtual 118MB)
$ docker diff c52-2
C /etc
D /etc/debian_version
C /tmp
A /tmp/x
$ docker exec c52-1 cat /etc/debian_version
13.8
```

`SIZE` is each container's own writable layer. `virtual` includes the shared image, so don't add the virtual numbers together. In `docker diff`, `A` is added, `C` changed and `D` deleted. The deletion in `c52-2` didn't affect `c52-1`.

**Start-up.** Five runs of `docker run --rm alpine:3.22 true` took 510 to 633 ms each on this machine. That includes creating, running and removing the container.

## What changes if…

**Follow-up:** “Developers have Apple laptops with ARM processors, and our servers are x86. The image built on a laptop fails on the server with `exec format error`. But you said containers run anywhere?”

<details>
<summary>Worked answer</summary>

Containers share the host's kernel and run directly on its processor, so the programs inside must be compiled for that processor. An `arm64` image can't run natively on an `amd64` server. I reproduced it by asking for the ARM version on an x86 machine:

```text
$ docker run --platform linux/arm64 alpine:3.22 true
exec /bin/true: exec format error
```

The fixes:
- Build for the server's platform: `docker build --platform linux/amd64 …`.
- Or build one multi-platform image with `docker buildx build --platform linux/amd64,linux/arm64 …`. Each machine then pulls the matching version.
- Better still, let continuous integration (CI) build the release image, so laptops don't matter.

**Common mistake:** “a container runs anywhere”. More precisely, it runs on any host with a compatible kernel and the same processor architecture.

</details>

## Practice and references

**Exercise:** Choose a container or a VM for each, with one reason:

1. A nightly report script that needs Java 21 while the host has Java 17.
2. A Windows Server application, on a Linux host.
3. A service that runs scripts uploaded by unknown users.
4. Twenty copies of the same web server on one machine.

<details>
<summary>Answer key</summary>

1. **Container.** Only the libraries differ, and the image brings its own Java.
2. **VM.** It needs a Windows kernel.
3. **VM, or a container runtime with VM-level isolation.** The code is untrusted, and ordinary containers share the kernel.
4. **Containers.** They share the image layers and one kernel, so twenty copies are cheap.

</details>

**References**

- Official: [Docker security: kernel namespaces](https://docs.docker.com/engine/security/) — Reading goal: understand what isolates containers from each other and from the host.
- Official: [OverlayFS storage driver](https://docs.docker.com/engine/storage/drivers/overlayfs-driver/) — Reading goal: see how image and container layers combine, and when files are copied up.
- Official: [Multi-platform builds](https://docs.docker.com/build/building/multi-platform/) — Reading goal: learn why architecture matters and how one tag can serve several.
- Study: [Docker Learn: What is a container?](https://docs.docker.com/learn/content/what-is-a-container/) — Reading goal: compare its containers-and-VMs picture with the diagram above.

**Related:** [F-051 what happens in `docker run`](F-051-docker-architecture-and-container-lifecycle.md) · [S-051 what a container is made of](../03-senior/S-051-docker-internals-namespaces-cgroups-runc.md) · [L-051 which legacy applications to containerise](../04-lead/L-051-docker-legacy-application-migration.md)
