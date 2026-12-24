# F-051 · What happens when you type `docker run`?

> “You type `docker run -d nginx` and press Enter. Tell me which parts of Docker get involved, in order. Then tell me what happens to that container, and to a file you saved inside it, when I stop it, start it again, and finally remove it.”

**ID:** F-051 · **Band:** Foundations · **Technology:** Docker · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Architecture · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **The client and the daemon are separate programs.** The `docker` command only sends a request. The daemon, `dockerd`, does the work.
- **You can name the chain:** client → `dockerd` → `containerd` → `runc` → your process, with the image coming from a registry if it isn't local.
- **`docker run` is several steps in one:** pull if needed, create, start.
- **A container lives as long as its main process,** process ID (PID) 1. When that process exits, the container is `Exited`.
- **Stopping keeps the container's files; removing deletes them.**

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The `docker` command is just a client. It sends a request to the Docker daemon, `dockerd`, usually over a local Unix socket. The daemon checks whether it has the `nginx` image. If not, it pulls it from the registry, which is Docker Hub by default.

Then the daemon creates the container: it records the settings, prepares a thin writable layer on top of the read-only image layers, and sets up networking. To start it, the daemon asks `containerd`, which manages container lifecycles. `containerd` starts a small shim process, and the shim uses `runc` to set up the isolation and launch the nginx process. `runc` then exits, and the shim stays as the parent of nginx.

So the running container is really just a process on the host with a restricted view of the system.

When you stop it, Docker sends SIGTERM to the main process, waits 10 seconds by default, then sends SIGKILL. The container is now `exited`, but it still exists, so a file you saved is still there when you start it again. When you remove it, its writable layer is deleted and that file is gone. A new container from the same image starts clean. If the data matters, it belongs in a volume.”

</details>

## How it works and why

**The parts.**

| Part | Job |
| --- | --- |
| `docker` | Command-line client. Turns your command into an API request |
| `dockerd` | The daemon. Manages images, containers, networks and volumes |
| Registry | Stores images. Docker Hub is the default |
| `containerd` | Manages the container's lifecycle |
| `containerd-shim-runc-v2` | One per container. Stays as the parent of your process |
| `runc` | Creates the isolated process, then exits |

Splitting the work this way has a practical benefit. The shim, not the daemon, is the parent of your process, which is what makes it possible to keep containers running while the daemon restarts, if you turn on the `live-restore` setting. By default, containers are shut down when the daemon stops.

**The steps.** Read the diagram top to bottom. Blue is the control side, green is where your process runs.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Control
  participant C as docker CLI
  participant D as dockerd
  end
  box rgb(254,243,199) Storage
  participant R as Registry
  end
  box rgb(220,252,231) Runtime
  participant T as containerd + shim
  participant P as nginx (PID 1)
  end
  C->>D: create container from nginx
  D->>R: pull image, only if it isn't local
  R-->>D: read-only layers
  D->>D: add writable layer, settings
  C->>D: start container
  D->>T: start task
  T->>P: runc sets up isolation, launches process
  C->>D: docker stop
  D->>P: SIGTERM, then SIGKILL after 10 s
  P-->>D: exit code recorded, state = exited
  C->>D: docker rm
  D->>D: delete writable layer
```

**The states.** A container is `created`, `running`, `paused`, `restarting`, `exited` or, rarely, `dead`. Three facts explain most surprises:

- `docker create` prepares a container without starting a process. `docker run` does create and start together.
- **There is no container without a process.** If the main process finishes, the container exits, even with `-d`. That's why `docker run -d ubuntu` seems to “stop immediately”: its default shell has no terminal, so it ends.
- `docker pause` freezes the processes; they keep their memory. `docker stop` ends them.

**Why stop and remove are separate.** An exited container keeps its logs, exit code and files, so you can investigate. That's useful, but it also means old containers pile up. Use `--rm` for one-off runs.

## Worked example

Real run on Docker Engine 29.1.3 (Linux).

**Create and start are two steps:**

```text
$ docker create --name web51 python:3.13-slim python -c 'import time; time.sleep(600)'
$ docker inspect -f '{{.State.Status}} pid={{.State.Pid}}' web51
created pid=0
$ docker start web51
$ docker inspect -f '{{.State.Status}} pid={{.State.Pid}}' web51
running pid=272964
```

**The container is an ordinary process on the host, and its parent is the shim:**

```text
$ ps -o pid,ppid,user,comm -p 272964,272846
    PID    PPID USER     COMMAND
 272846       1 root     containerd-shim
 272964  272846 root     python
```

**Write a file, stop, start, then remove:**

```text
$ docker exec web51 sh -c 'echo hello > /tmp/note'
$ docker stop web51                 # took 10.4 seconds
$ docker inspect -f '{{.State.Status}} exit={{.State.ExitCode}}' web51
exited exit=137
$ docker start web51
$ docker exec web51 cat /tmp/note
hello
$ docker rm web51
Error response from daemon: cannot remove container "web51": container is running: stop the container before removing or force remove
$ docker rm -f web51
$ docker run --name web51 -d python:3.13-slim sleep 600
$ docker exec web51 cat /tmp/note
cat: /tmp/note: No such file or directory
```

Two things to notice. The file survived stop and start, but not removal. And the stop took the full 10 seconds and ended with 137 (128 + signal 9), because this small Python program doesn't handle SIGTERM, so Docker had to kill it. [F-019](F-019-sigterm-versus-sigkill.md) explains why.

## What changes if…

**Follow-up:** “`docker run -d myapp` prints a container ID, but `docker ps` shows nothing. What do you do?”

<details>
<summary>Worked answer</summary>

`docker ps` lists only running containers. The ID means the container was created, so it probably started and then exited. Check in this order:

1. `docker ps -a` shows exited containers and their exit code.
2. `docker logs <name>` shows what the program printed before it ended.
3. `docker inspect -f '{{.State.ExitCode}} {{.State.Error}}' <name>` gives the details.

Exit code 0 means the main process simply finished, so nothing was keeping the container alive. A non-zero code means it failed, and the logs usually say why.

**Common mistake:** adding `sleep infinity` or `tail -f /dev/null` to “keep the container running”. The container stays up, but the application is still broken, and now it looks healthy. Run the application itself as the main process in the foreground.

</details>

## Practice and references

**Exercise:** Without running it first, predict the status and exit code after each step. Then check with `docker ps -a`.

1. `docker run --name a1 alpine:3.22 echo hi`
2. `docker run -d --name a2 alpine:3.22 sleep 300`, then `docker pause a2`
3. `docker unpause a2 && docker kill a2`

Clean up with `docker rm -f a1 a2`.

<details>
<summary>Answer key</summary>

1. `Exited (0)`. `echo` finished successfully, so the container ended.
2. `Up … (Paused)`. The process still exists but is frozen.
3. `Exited (137)`. `docker kill` sends SIGKILL straight away, with no grace period: 128 + 9.

Everything runs locally and costs nothing.

</details>

**References**

- Official: [Docker security: kernel namespaces and the daemon](https://docs.docker.com/engine/security/) — Reading goal: see what Docker sets up when a container starts, and why the daemon is privileged.
- Official: [docker container stop](https://docs.docker.com/reference/cli/docker/container/stop/) — Reading goal: confirm the SIGTERM, grace period, SIGKILL order.
- Official: [Live restore](https://docs.docker.com/engine/daemon/live-restore/) — Reading goal: learn what happens to containers when the daemon stops.
- Study: [Docker Learn: What is a container?](https://docs.docker.com/learn/content/what-is-a-container/) — Reading goal: read the short guided explanation of images, containers and registries.

**Related:** [F-052 containers versus virtual machines](F-052-docker-image-container-or-virtual-machine.md) · [F-055 volumes and persistence](F-055-docker-volumes-bind-mounts-lost-database.md) · [S-051 what a container is made of](../03-senior/S-051-docker-internals-namespaces-cgroups-runc.md)
