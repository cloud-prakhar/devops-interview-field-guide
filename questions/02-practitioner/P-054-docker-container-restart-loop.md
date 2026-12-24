# P-054 · A container keeps restarting on one host

> “After last night's deploy, `docker ps` on one host shows `Restarting (1) 12 seconds ago` for our worker. You can't `exec` into it, because it's never up long enough. The previous version ran fine for weeks. How do you find the cause, and how do you get service back while you're looking?”

**ID:** P-054 · **Band:** Practitioner · **Technology:** Docker · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **Restore service first:** go back to the previous image, and keep the broken container for evidence.
- **Read the exit code before guessing.** It separates “never started” from “crashed” from “was killed”.
- **You can investigate a container that won't stay up:** logs, `inspect`, events, and the same image with a different entrypoint.
- **You know what a restart policy does,** including the growing delay, and that it hides failures if nobody alerts on it.
- **You compare what changed:** image, configuration and host.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The restart policy is doing its job: the process exits, and Docker starts it again with a growing delay. My job is to find out why it exits.

Because it started with a deploy, I'd go back to the previous image straight away to restore service. I'd rename the broken container and set its restart policy to `no`, rather than remove it, so I keep its logs and settings.

Then the exit code, with `docker inspect`. The `1` in `Restarting (1)` is already a clue: the application started and ended itself with an error. So I'd read `docker logs --tail 50`. Often that's enough: a missing variable, a refused connection, a failed migration.

Other codes would send me elsewhere. 125 means Docker couldn't create the container. 126 and 127 mean the command couldn't be executed or wasn't found. 137 means SIGKILL, so I'd check `OOMKilled` to see if it was memory. 139 is a segmentation fault.

If the logs are empty, I'd start the same image by hand with a shell as the entrypoint, with the same environment and mounts, and run the command myself.

And I'd ask why only this host. Same image digest? Same environment file? Is the disk full? Different processor architecture? Comparing `docker inspect` with a healthy host answers that quickly.

Afterwards, I'd make the app say clearly which setting is missing, have the deploy wait for health before it's called successful, and alert on restarts.”

</details>

## How it works and why

**Exit codes, from most to least specific.**

| Code | Meaning | Look at |
| --- | --- | --- |
| 0 | Finished normally | Is this the right command? With `always`, a job that finishes will loop |
| 1–124 | Defined by the application | `docker logs` |
| 125 | Error from Docker itself: bad option, port in use, invalid mount | The `docker run` output, `State.Error` |
| 126 | Command found, but couldn't be invoked | Execute permission |
| 127 | Command not found | `PATH`, a typo, the wrong base image |
| 137 | 128 + 9, SIGKILL | `OOMKilled`; who ran `docker kill`; a stop that timed out |
| 139 | 128 + 11, segmentation fault | Native libraries, architecture |
| 143 | 128 + 15, SIGTERM | A normal stop |

Application codes can overlap with these, so treat a code as a pointer, not as proof.

**Restart policies.**

| Policy | Restarts after a crash | After a manual stop and a daemon restart |
| --- | --- | --- |
| `no` | No | No |
| `on-failure[:max]` | Only on a non-zero code, up to the maximum | No |
| `always` | Yes | Starts again |
| `unless-stopped` | Yes | Stays stopped |

The delay starts at 100 milliseconds and doubles, up to one minute. It resets once the container has run for 10 seconds. So a container that crashes after 15 seconds restarts quickly, for ever.

**Unhealthy doesn't mean restarted.** Restart policies react to the process *exiting*. With plain Docker Engine, a container that fails its health check stays up and is only labelled `unhealthy`. I tested it: `unhealthy restarts=0 running=true`.

Follow the diagram from the exit code. Amber boxes are checks, green ones are fixes.

```mermaid
flowchart TD
  R["Restarting (N)"] -->|"first: roll back,<br/>keep the old container"| E{"Exit code?"}
  E -->|"125, 126, 127"| ST["Never started<br/>State.Error, command, mounts"]
  E -->|"1 to 124"| L["App ended itself<br/>docker logs --tail 50"]
  E -->|"137"| O{"OOMKilled?"}
  E -->|"0"| Z["Job finished<br/>policy is wrong"]
  O -->|"true"| MEM["Memory limit reached:<br/>find leak or resize"]
  O -->|"false"| K["Something sent SIGKILL:<br/>stop timeout, kill, host OOM"]
  L -->|"logs empty"| SH["Same image, shell entrypoint:<br/>run the command by hand"]
  L -->|"clear error"| FX["Fix config or code,<br/>redeploy, watch restarts"]
  SH -->|"reproduced"| FX
  ST -->|"corrected"| FX
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef check fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class R bad
  class E,O,ST,L,Z,K,SH check
  class MEM,FX good
```

## Worked example

Real runs on Docker Engine 29.1.3.

**A crash loop, and its growing delay.** The container prints an error and exits with 1, using `--restart on-failure:6`:

```text
$ docker inspect -f 'exit={{.State.ExitCode}} oom={{.State.OOMKilled}} restarts={{.RestartCount}}' c54
exit=1 oom=false restarts=6
$ docker logs --tail 1 c54
FATAL: DB_URL is not set
$ docker events --since 25s --until 0s --filter container=c54 --filter event=start ...
start 2: +0.45 s
start 3: +0.44 s
start 4: +0.69 s
start 5: +1.05 s
start 6: +1.82 s
start 7: +3.39 s
```

Those gaps include the time to start and stop, so they're a little longer than the documented 100, 200, 400 ms and so on.

**You can't `exec` into a restarting container:**

```text
$ docker exec c54b sh
Error response from daemon: Container 3ba7b6e9… is restarting, wait until the container is running
```

**So open the same image with a shell instead:**

```bash
docker update --restart=no worker && docker rename worker worker-broken
docker inspect -f '{{json .Config.Env}} {{json .Config.Cmd}} {{json .Mounts}}' worker-broken
docker run --rm -it --env-file worker.env --entrypoint sh registry.example.com/shop/worker:new
```

For files inside the stopped container, `docker cp worker-broken:/app/config.yaml .` works without starting it.

**Five failures and what they looked like:**

| Cause | What I saw | Code |
| --- | --- | --- |
| Command doesn't exist | `exec: "nosuchcmd": executable file not found in $PATH` | 127 |
| File isn't executable | `exec: "/etc/hostname": permission denied` | 126 |
| Script saved with Windows line endings | `exec /e.sh: no such file or directory` | 255 |
| Image for another processor | `exec /bin/true: exec format error` | 255 |
| 64 MB limit exceeded | `OOMKilled=true` | 137 |

The third one misleads people: the script *is* there. What's missing is the interpreter `/bin/sh\r`, with an invisible carriage return.

## What changes if…

**Follow-up:** “The exit code is 137, `OOMKilled` is false, and it happens only during deploys. What now?”

<details>
<summary>Worked answer</summary>

137 means SIGKILL, and `OOMKilled=false` makes the container's own memory limit unlikely. The timing points to the deploy: `docker stop` sends SIGTERM, waits 10 seconds by default, then sends SIGKILL. In my test, `docker kill` gave the same result: `oom=false exit=137`.

Confirm it with `docker events`: a `kill` event with signal 15, then one with signal 9 about 10 seconds later. The usual reasons are:
- The app doesn't handle SIGTERM, or a shell is process ID 1 and doesn't pass it on. Fix that with exec form, or `--init` for apps that can't manage it.
- The app handles it, but needs longer to finish its work. Raise the timeout with `docker stop -t` or `stop_grace_period` in Compose, and make jobs safe to retry.

If it had *not* been during a deploy, I'd check the host's kernel log for a host-wide out-of-memory kill. See [P-018](P-018-oom-killer-and-cgroup-memory.md).

**Common mistake:** raising the memory limit because “137 means out of memory”. Check `OOMKilled` and the events first.

</details>

## Practice and references

**Exercise:** Start `docker run -d --name loop --restart always alpine:3.22 sh -c 'sleep 12; exit 3'`. Predict: which exit code will `docker ps` show, will the delay between restarts grow, and what happens after `docker stop loop`? Then run it, and clean up with `docker rm -f loop`.

<details>
<summary>Answer key</summary>

- Exit code 3 appears briefly as `Restarting (3)`.
- The delay doesn't grow. The container runs for more than 10 seconds each time, so the delay resets to 100 ms. Restart *count* is a better alert than status, because you'll nearly always see `Up`.
- After `docker stop`, it stays stopped, until the Docker daemon restarts. Then `always` starts it again. `unless-stopped` would not.

</details>

**References**

- Official: [Start containers automatically](https://docs.docker.com/engine/containers/start-containers-automatically/) — Reading goal: compare the four restart policies, and the 10-second rule.
- Official: [Running containers: exit status](https://docs.docker.com/engine/containers/run/#exit-status) — Reading goal: learn what 125, 126 and 127 mean.
- Official: [docker container run: restart policies](https://docs.docker.com/reference/cli/docker/container/run/#restart) — Reading goal: confirm the doubling delay and the one-minute maximum.
- Study: [Troubleshooting the Docker daemon](https://docs.docker.com/engine/daemon/troubleshoot/) — Reading goal: know the host-level problems that look like application crashes.

**Related:** [F-036 CrashLoopBackOff in Kubernetes](../01-foundations/F-036-kubernetes-crashloopbackoff.md) · [F-019 SIGTERM versus SIGKILL](../01-foundations/F-019-sigterm-versus-sigkill.md) · [P-018 the OOM killer](P-018-oom-killer-and-cgroup-memory.md)
