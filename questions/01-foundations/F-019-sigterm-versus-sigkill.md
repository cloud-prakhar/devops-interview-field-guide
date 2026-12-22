# F-019 · SIGTERM versus SIGKILL

> “What's the difference between `kill` and `kill -9`? When a service is stopped, which one does it get, and why does it matter for a deployment?”

**ID:** F-019 · **Band:** Foundations · **Technology:** Linux · **Style:** Concept · **Roles:** DevOps, SRE · **Domains:** Reliability · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **SIGTERM** (signal 15, the default for `kill`) is a polite request. A program can catch it and shut down cleanly.
- **SIGKILL** (signal 9) can't be caught, blocked or ignored. The kernel ends the process at once, with no clean-up.
- **Stop flows send SIGTERM first, then SIGKILL after a grace period.** This is true of systemd, `docker stop` and Kubernetes Pod deletion.
- The **application must handle SIGTERM**: finish or hand back in-flight work, close connections, then exit within the grace period.
- You can read **exit codes**: 143 is 128 + 15 (terminated by SIGTERM), and 137 is 128 + 9 (killed).

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“`kill` with no option sends SIGTERM. It asks the process to stop, and the process can catch it, finish what it's doing, flush data, close connections and exit. `kill -9` sends SIGKILL, which the program never sees: the kernel removes it immediately. Open transactions are cut off, temporary files stay behind, and in-memory buffers are lost.

Service managers combine the two. systemd sends SIGTERM to the unit's processes and waits for the stop timeout, 90 seconds by default, before sending SIGKILL. `docker stop` waits 10 seconds by default for Linux containers. Kubernetes gives a Pod a 30-second grace period by default.

For deployments, this means every service should handle SIGTERM: stop accepting new work, finish or return in-flight requests within the grace period, then exit. If an app ignores SIGTERM, every deploy waits for the full timeout and then kills it anyway, which looks like slow, lossy deploys. I only use `kill -9` as a last resort after SIGTERM has had its chance, and I record it, because it can leave state behind.”

</details>

## How it works and why

**Signals.** A signal is a small notification the kernel delivers to a process. Each signal has a default action, and a program can install a **handler** to replace it for most signals. The `signal(7)` manual page lists SIGTERM with the default action “Term” (terminate), and states: “The signals SIGKILL and SIGSTOP cannot be caught, blocked, or ignored.”

**Why both exist.**
- **SIGTERM** lets the program run its own shutdown logic. That's the only way to drain a queue consumer, commit or roll back a transaction, or remove a lock file.
- **SIGKILL** guarantees the process stops even if it's stuck or ignoring signals. The price is that nothing in the program runs, so clean-up is left to the kernel (which closes file descriptors and frees memory) and to whoever runs next.

**The standard stop sequence.**

| Manager | First signal | Waits | Then |
| --- | --- | --- | --- |
| systemd | SIGTERM (`KillSignal=`) | `TimeoutStopSec=`, default 90 s | SIGKILL (unless `SendSIGKILL=no`) |
| `docker stop` | SIGTERM (or the image's `STOPSIGNAL`) | 10 s for Linux containers | SIGKILL |
| Kubernetes Pod deletion | SIGTERM, after any `preStop` hook finishes | `terminationGracePeriodSeconds`, default 30 s, counted from before the hook | SIGKILL |

**Exit codes.** When a process ends because of signal N, bash reports exit status 128 + N. So 143 means SIGTERM ended it without a handler, and 137 means SIGKILL. If you see 137 in a container, the cause is either a forced kill after the grace period or the kernel's out-of-memory killer, so check both.

**Process 1 in containers.** In a container, your app is often process ID (PID) 1 of its own PID namespace. The `pid_namespaces(7)` page says signals reach that “init” process only if it has installed a handler for them; SIGKILL and SIGSTOP from outside are the exception and are “forcibly delivered”. So an app with no SIGTERM handler ignores `docker stop`'s SIGTERM and is killed when the grace period ends. Handle SIGTERM explicitly, or run a small init process.

The diagram shows the stop sequence with a grace period. The green block is the graceful path; the red block runs only if the grace period runs out.

```mermaid
sequenceDiagram
  autonumber
  participant M as Service manager
  participant A as Application
  participant K as Kernel
  M->>A: SIGTERM (please stop)
  rect rgb(220, 252, 231)
    A->>A: Stop taking new work
    A->>A: Finish or return in-flight work
    A-->>M: Exit 0 within grace period
  end
  rect rgb(254, 226, 226)
    Note over M,K: Only if still running after the grace period
    M->>K: SIGKILL
    K-->>A: Process removed, no clean-up runs
  end
```

## Worked example

Real output from a local test on Linux (bash 5.2, Python 3.12). The worker installs a SIGTERM handler:

```python
import signal, sys, time

def on_term(signum, frame):
    print("SIGTERM received: finishing current job, closing connections", flush=True)
    time.sleep(1)          # stand-in for draining work
    print("clean exit", flush=True)
    sys.exit(0)

signal.signal(signal.SIGTERM, on_term)
print("worker started", flush=True)
while True:
    time.sleep(0.2)
```

```text
$ python3 worker.py & P=$!; sleep 0.5; kill -TERM $P; wait $P; echo "exit=$?"
worker started
SIGTERM received: finishing current job, closing connections
clean exit
exit=0

# A process with no handler, sent SIGTERM:
exit=143

# The worker, sent SIGKILL: the handler never runs
/bin/bash: line 33: 42751 Killed                  python3 worker.py
exit=137

# Trying to install a SIGKILL handler fails:
OSError [Errno 22] Invalid argument
```

The same worker under systemd would get SIGTERM on `systemctl stop`, and SIGKILL only if the drain took longer than `TimeoutStopSec=`.

## What changes if…

**Follow-up:** “A queue worker takes up to two minutes to finish a job. Deploys keep producing half-processed jobs. What do you change?”

<details>
<summary>Answer</summary>

Two things. First, make sure the worker handles SIGTERM: stop fetching new messages, then either finish the current job or put it back on the queue (for example by not acknowledging it, so it becomes visible again). Second, make the grace period match the worst case. Under systemd, raise `TimeoutStopSec=` for that unit; in Kubernetes, raise `terminationGracePeriodSeconds`. If jobs can't be bounded, make them resumable or idempotent so a forced kill is safe to retry.

**Common mistake:** raising the grace period without a SIGTERM handler. The worker keeps running jobs until the timer ends and is then killed anyway, so deploys get slower and the problem stays.

</details>

## Practice and references

**Exercise:** Save the worker above, start it in the background and send it `kill -TERM`, then `kill -KILL`. Record the output and exit code each time. Then remove the handler line and send SIGTERM again. Explain the three exit codes.

<details>
<summary>Answer key</summary>

With the handler and SIGTERM, the handler prints both lines and the exit code is 0, because the program chose to exit cleanly. With SIGKILL, the handler never runs and the exit code is 137 (128 + 9). Without a handler, SIGTERM's default action terminates the process and the exit code is 143 (128 + 15). Everything runs locally; nothing to tear down besides stopping the background job.

</details>

**References**

- Official: [signal(7) — Linux manual page](https://man7.org/linux/man-pages/man7/signal.7.html) — Reading goal: read the default action of each signal and the rule that SIGKILL and SIGSTOP can't be caught.
- Official: [pid_namespaces(7) — Linux manual page](https://man7.org/linux/man-pages/man7/pid_namespaces.7.html) — Reading goal: understand why process 1 in a container ignores signals it has no handler for.
- Official: [systemd.kill](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html) — Reading goal: follow how systemd sends `KillSignal=` then SIGKILL, and what `KillMode=` changes.
- Official: [systemd-system.conf](https://www.freedesktop.org/software/systemd/man/latest/systemd-system.conf.html) — Reading goal: find the 90-second `DefaultTimeoutStopSec=`.
- Official: [docker container stop](https://docs.docker.com/reference/cli/docker/container/stop/) — Reading goal: see the SIGTERM, grace period, SIGKILL sequence and its defaults.
- Official: [Container Lifecycle Hooks](https://kubernetes.io/docs/concepts/containers/container-lifecycle-hooks/) — Reading goal: see that a `preStop` hook must finish before SIGTERM is sent, and that it uses up the same grace period.
- Official: [Pod Lifecycle](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) — Reading goal: read how Pod termination and the 30-second default grace period work.
- Study: [Bash Reference Manual: Exit Status](https://www.gnu.org/software/bash/manual/html_node/Exit-Status.html) — Reading goal: learn why a signal ends a command with status 128 + N.

**Related:** [F-018 permission denied running a script](F-018-permission-denied-running-a-script.md)
