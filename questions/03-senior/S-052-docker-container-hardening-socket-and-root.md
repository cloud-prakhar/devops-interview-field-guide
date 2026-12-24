# S-052 · A container runs privileged with the Docker socket mounted: harden it

> “A security review found this on a production host: a monitoring agent running with `--privileged` and `/var/run/docker.sock` mounted read-only, next to fifteen application containers that all run as root with default settings. The team says, ‘the socket is read-only, so it's fine.’ How bad is it, what do you fix first, and how do you harden the rest without breaking them?”

**ID:** S-052 · **Band:** Senior · **Technology:** Docker · **Style:** Hands-on · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Security · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **The socket equals root on the host.** `:ro` protects the socket *file*, not the API behind it.
- **You rank by blast radius:** the agent first, then containers exposed to the internet, then the rest.
- **You know what each control stops,** rather than reciting flags.
- **You harden by measuring what the app needs,** starting from nothing and adding back.
- **You make it permanent:** defaults on the daemon, checks in the pipeline, and dated exceptions.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“It's serious. Anyone who controls that agent controls the host. With the socket, you can ask the daemon to create a new container that mounts the host's root filesystem. The read-only mount doesn't help: it stops you replacing the socket file, but not sending requests through it. And `--privileged` alone gives all capabilities, all devices and no seccomp filter.

So the agent comes first. I'd ask what it needs. If it's container metrics, then a proxy that allows only a few read endpoints, on a private network, can replace the raw socket. Host metrics need read-only mounts of `/proc` and `/sys`, not privileged mode. Even read access to the API reveals environment variables, so that's still sensitive. While that's being changed, I'd check the agent's image source and its exposure, and look through its history for anything unexpected.

For the fifteen applications, I'd work in order of exposure and use one baseline: non-root user, all capabilities dropped, `no-new-privileges`, read-only root filesystem with a small `tmpfs`, and limits for memory, CPU and processes. In staging, I'd apply it, run the tests, see what breaks, and add back only that. Typically, one or two apps need a writable folder or a single capability.

Then I'd make it stick: daemon defaults where they exist, a pipeline check that rejects privileged mode and socket mounts, and a register of exceptions with owners and expiry dates. And we'd patch the kernel and runtime, because no container setting protects against a kernel flaw.”

</details>

## How it works and why

**What each control does, and what it stops.**

| Control | Effect | Stops |
| --- | --- | --- |
| Non-root `USER` | No effective capabilities; ordinary file permissions | Most follow-up steps after a break-in |
| `--cap-drop ALL` | Removes even the 14 default capabilities | Changing file owners, raw packets, binding low ports as root |
| `no-new-privileges` | Setuid programs can't gain privileges | Becoming root through a leftover setuid binary |
| `--read-only` + `tmpfs` with `noexec` | Can't change the app or run dropped files | Persistence and downloaded tools |
| Default seccomp profile | Blocks around 44 of 300+ system calls | Kernel features containers rarely need |
| Memory, CPU and PID limits | Bound resource use | One container taking down the host |
| User namespaces or rootless mode | Root inside isn't root outside | Damage after an escape |
| *Not* mounting the socket | No control over the daemon | A direct path to host root |

Keep the default seccomp and AppArmor profiles. Turning them off because “something didn't work” removes protection for every kind of attack in order to fix one call.

**Why the socket matters so much.** The Docker documentation is clear that only trusted users should control the daemon, because it can share any host directory with a container, with no limits on what it does there.

The diagram shows two paths from a compromised container. Red leads straight to the host. Green is the hardened container, where each layer has to be broken separately.

```mermaid
flowchart LR
  A["Attacker runs code<br/>in a container"] -->|"socket mounted, even :ro"| S["Docker API"]
  S -->|"create container with -v /:/host"| H["Root on the host<br/>and all 15 apps"]
  A -->|"--privileged"| D["All devices, all capabilities,<br/>no seccomp"]
  D -->|"mount the host disk"| H
  A -->|"hardened container"| N["Non-root, no capabilities"]
  N -->|"setuid blocked"| R["Read-only filesystem,<br/>noexec /tmp"]
  R -->|"only allowed networks"| C["Contained:<br/>needs a kernel or runtime flaw"]
  C -.->|"patch the host quickly"| H
  classDef att fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class A att
  class S,D,H bad
  class N,R,C good
  linkStyle 0,1,2,3 stroke:#dc2626,stroke-width:2px
  linkStyle 4,5,6 stroke:#15803d,stroke-width:2px
```

**How to roll it out without outages.**

1. **Inventory** what runs now (the command is below), and rank by exposure and privilege.
2. **Try the strict baseline in staging** with real tests, including start-up, log rotation and shutdown.
3. **Add back the minimum,** and write down why.
4. **Release one service at a time,** with the old settings ready as rollback. Watch for `Permission denied` and `Operation not permitted`.
5. **Prevent new cases** in the pipeline.

## Worked example

Real runs on Docker Engine 29.1.3.

**Inventory:**

```bash
docker ps -q | xargs docker inspect -f \
 '{{.Name}} user={{.Config.User}} priv={{.HostConfig.Privileged}} ro={{.HostConfig.ReadonlyRootfs}} caps={{.HostConfig.CapDrop}} sec={{.HostConfig.SecurityOpt}} binds={{.HostConfig.Binds}}'
```

An empty `user=` means root. Look for `docker.sock` in `binds`.

**Prove that `:ro` on the socket doesn't help.** From an ordinary container with the socket mounted `:ro`, I sent the API a request to create a container with the host's root directory mounted:

```text
$ docker run --rm -v /var/run/docker.sock:/var/run/docker.sock:ro python:3.13-slim python -c "…POST /containers/create…"
HTTP/1.0 201 Created
$ docker ps -a --filter status=created --format '{{.ID}} {{.Image}} {{.Mounts}}'
cc37851ce70a alpine:3.22 /
```

It was accepted. I removed the container without starting it. Do this only on your own machine.

**What privileged mode really adds:**

| | Capability mask (`CapEff`) | Entries in `/dev` | Seccomp |
| --- | --- | ---: | --- |
| Default, root | `00000000a80425fb` (14 capabilities) | 15 | 2 (filter active) |
| `--privileged` | `000001ffffffffff` (all) | 181 | 0 (off) |
| `--user 10001` | `0000000000000000` | — | 2 |
| `--cap-drop ALL` | `0000000000000000` | — | 2 |

**`no-new-privileges` in action.** The image contains a setuid copy of `id` and runs as user 10001:

```text
$ docker run --rm suid52 suid-id
uid=10001 gid=0(root) euid=0(root) groups=0(root)      <- became root
$ docker run --rm --security-opt no-new-privileges suid52 suid-id
uid=10001 gid=0(root) groups=0(root)                   <- stayed 10001
```

It also shows a detail people miss: with `USER 10001` and no group, the group is still 0. Write `USER 10001:10001`.

**The baseline:**

```text
$ docker run -d --name h52 --user 10001:10001 --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,size=16m --cap-drop ALL \
    --security-opt no-new-privileges --pids-limit 100 --memory 128m --cpus 0.5 \
    python:3.13-slim python -m http.server 8080
$ docker exec h52 python -c "import urllib.request as u;print(u.urlopen('http://127.0.0.1:8080').status)"
200
$ docker exec h52 sh -c 'cp /bin/ls /tmp/ls && /tmp/ls'
sh: 1: /tmp/ls: Permission denied
$ docker exec h52 touch /etc/x
touch: cannot touch '/etc/x': Read-only file system
```

**Daemon defaults** in `/etc/docker/daemon.json` help with containers that forget:

```json
{"no-new-privileges": true, "icc": false, "live-restore": true,
 "log-driver": "local"}
```

`icc: false` blocks traffic between containers on the *default* bridge only. Test these in staging, because they affect new containers on the whole host.

## What changes if…

**Follow-up:** “Our CI jobs mount the Docker socket too, because they build images. The same problem? What do you do instead?”

<details>
<summary>Worked answer</summary>

It's the same problem, and often a worse one: CI runs code from every branch, so anyone who can open a pull request may be able to control the build host and read other jobs' secrets.

| Option | Isolation | Cost |
| --- | --- | --- |
| A new virtual machine for each job | Strong | Start time; empty cache |
| Remote BuildKit service, jobs send only the build | Good: jobs get a build API, not the host | One more service; access control and cache separation |
| Rootless BuildKit in the job | Reasonable | Some kernel features required; relaxed seccomp or AppArmor in some setups |
| Docker-in-Docker, privileged | Weak: privileged on the host's kernel | Easy, which is why it's common |
| Mounted socket | None | — |

I'd use one-job virtual machines for untrusted code, and a remote or rootless builder for internal repositories. See [S-013](S-013-self-hosted-runner-isolation-design.md) for the runner side.

**Common mistake:** replacing the socket with privileged Docker-in-Docker and calling it isolated. The inner daemon is separate, but a privileged container can still reach the host.

</details>

## Practice and references

**Exercise:** An nginx container has to listen on port 80. With `--user 101 --cap-drop ALL --read-only` it won't start. List the likely reasons and the smallest fix for each.

<details>
<summary>Answer key</summary>

- **Cache and PID files:** nginx writes to `/var/cache/nginx` and `/var/run`. The log says `mkdir() "/var/cache/nginx/client_temp" failed (30: Read-only file system)`. Add `--tmpfs /var/cache/nginx:uid=101,gid=101` and the same for `/var/run`.
- **Port 80 is probably not the problem.** Traditionally only root may bind ports below 1024, but Docker sets `net.ipv4.ip_unprivileged_port_start` to 0 in containers with their own network (I checked on 29.1.3). With only the two `tmpfs` mounts added, `nginx:1.29-alpine` served port 80 as user 101 with no capabilities. If your platform doesn't do that, listen on 8080 inside and publish `-p 80:8080`, rather than adding `NET_BIND_SERVICE`.
- **The `user` directive** in the default configuration causes only a warning when nginx isn't root.

The image `nginxinc/nginx-unprivileged` has these changes built in. Read the error log after each step, rather than adding several exceptions at once.

</details>

**References**

- Official: [Docker Engine security](https://docs.docker.com/engine/security/) — Reading goal: read the section on the daemon's attack surface and why API access equals host access.
- Official: [Seccomp security profiles](https://docs.docker.com/engine/security/seccomp/) — Reading goal: see what the default profile blocks, and why not to disable it.
- Official: [capabilities(7)](https://man7.org/linux/man-pages/man7/capabilities.7.html) — Reading goal: look up `CAP_SYS_ADMIN`, and see why it's nearly the same as root.
- Official: [NIST SP 800-190, Application Container Security Guide](https://csrc.nist.gov/pubs/sp/800/190/final) — Reading goal: use its risk categories (image, registry, orchestrator, container, host) to structure a review.
- Study: [CIS Docker Benchmark](https://www.cisecurity.org/benchmark/docker) — Reading goal: compare your daemon settings with the published recommendations.

**Related:** [P-051 production-ready Dockerfile](../02-practitioner/P-051-docker-production-ready-dockerfile-review.md) · [S-039 multi-tenant Kubernetes](S-039-kubernetes-multi-tenant-namespace-security.md) · [S-013 runner isolation](S-013-self-hosted-runner-isolation-design.md) · [L-052 governing base images](../04-lead/L-052-docker-base-image-governance.md)
