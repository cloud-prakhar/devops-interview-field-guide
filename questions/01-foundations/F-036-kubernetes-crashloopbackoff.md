# F-036 · A Pod is in CrashLoopBackOff: find out why

> “After a deploy, the API Pod shows `CrashLoopBackOff` with a rising restart count. `kubectl logs` shows nothing useful. Walk me through finding the cause and getting the service back.”

**ID:** F-036 · **Band:** Foundations · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **CrashLoopBackOff isn't the cause.** It means the container keeps exiting and the kubelet is waiting longer between restarts: 10 s, 20 s, 40 s and so on, up to 5 minutes.
- **Read the crashed container's output.** `kubectl logs <pod>` shows the most recent container. If that one has already been restarted and is running or starting, `kubectl logs <pod> --previous` shows the one that died. Try both.
- **Read the last termination state:** reason and exit code in `kubectl describe pod`. Exit 1 is an application error, 137 means killed (often `OOMKilled`), and a `StartError` with exit 128 means the command couldn't even start.
- **Common causes:** missing configuration or a missing Secret, a wrong command or image, out of memory, a liveness probe killing a slow starter, or a dependency the app treats as fatal at start-up.
- **Recovery:** roll back if a deploy caused it, then fix forward. Check the new Pod reaches `Running` and Ready.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“CrashLoopBackOff just says the container keeps exiting, and the kubelet is backing off between restarts: 10 seconds, then 20, 40, up to 5 minutes. So the job is to find why it exits.

First, the logs of the container that crashed. `kubectl logs <pod>` shows the most recent container. If it has already been restarted, its output may be just the start-up banner, and `kubectl logs <pod> --previous` shows the one that died. In my test, the crashed container's output was `FATAL: DATABASE_URL is not set`.

Second, `kubectl describe pod`, looking at Last State. Reason `Error` with exit code 1 means the app itself exited with an error. `OOMKilled` with 137 means it hit its memory limit. `StartError` with 128, and a message like `exec: "/bin/serve-api": no such file or directory`, means the command in the spec doesn't exist in the image. That last one shows as `RunContainerError` in `kubectl get pods`, and there are no logs at all, because the process never ran. The events at the bottom of `describe` also show back-offs and probe failures.

If a deploy caused it, I'd roll back first with `kubectl rollout undo`, as long as the old version still works. Then I'd fix the real problem. In the missing-variable case, that means adding the variable from a Secret, `kubectl set env deployment/api --from=secret/api-db`, or better, in the manifest. Then I'd confirm the new Pod is Running and Ready, and that its logs show a clean start.”

</details>

## How it works and why

**The back-off.** The Pod lifecycle docs say that after containers in a Pod exit, the kubelet restarts them with an exponential back-off delay (10 s, 20 s, 40 s, …), capped at 300 seconds. Once a container has run for 10 minutes without problems, the kubelet resets the back-off timer. Newer clusters can change this: an alpha feature gate (`ReduceDefaultCrashLoopBackOffDecay`) starts at 1 s and caps at 60 s, and a beta setting (`maxContainerRestartPeriod` in the kubelet configuration) lets administrators set the maximum per node.

**Status is a display field.** The docs note that `CrashLoopBackOff` can appear in the Status column of some kubectl commands, but it isn't a Pod phase. The phase is usually still `Running`. Between restarts, the Status column flips between `Error`, `CrashLoopBackOff` and briefly `Running`.

**Reading the evidence.**

| What you see | Where | Usually means |
| --- | --- | --- |
| Last State `Error`, exit code 1 | `describe pod` | The app exited on purpose: bad config, failed start-up check |
| Last State `OOMKilled`, exit code 137 | `describe pod` | Hit the container memory limit |
| `StartError`, exit code 128, `exec: ... no such file or directory` | `describe pod`; Status `RunContainerError` | The command or entrypoint isn't in the image |
| `Liveness probe failed` then `Killing` events | `describe pod` events | A liveness probe is killing the container, often a slow starter |
| Little in `logs`, the error in `logs --previous` | `kubectl logs` | You were looking at a container that had already restarted |
| `logs --previous` fails with `unable to retrieve container logs` | `kubectl logs` | The latest container is the crashed one, so use plain `logs` |

The diagram follows the loop: the container starts and exits, the kubelet records the termination and waits longer each time, and the diagnosis comes from the previous logs and the last state.

```mermaid
flowchart LR
  S["container starts"] -->|"exits (code 1)"| T["Last State: Terminated<br/>reason, exit code"]
  T -->|"restart after 10s, 20s, 40s … ≤300s"| S
  T -->|"kubectl logs, or --previous<br/>after a restart"| L["FATAL: DATABASE_URL<br/>is not set"]
  T -->|"kubectl describe pod"| D["reason Error, exit 1<br/>events: BackOff"]
  L -->|"fix config or roll back"| F["new Pod Running 1/1"]
  D --> F
  classDef loop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef look fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class S,T loop
  class L,D look
  class F ok
```

## Worked example

All real runs on a local k3s cluster (Kubernetes v1.37.4).

**An API that refuses to start without its database URL:**

```yaml
containers:
- name: api
  image: busybox:1.37
  command: ["sh", "-c", "echo starting api v2; if [ -z \"$DATABASE_URL\" ]; then echo 'FATAL: DATABASE_URL is not set' >&2; exit 1; fi; sleep 3600"]
```

```text
$ kubectl get pods
api-6f58477956-np5dw   0/1   CrashLoopBackOff   4 (65s ago)   2m43s
$ kubectl logs api-6f58477956-np5dw --previous
starting api v2
FATAL: DATABASE_URL is not set
$ kubectl describe pod api-6f58477956-np5dw
    Last State:     Terminated
      Reason:       Error
      Exit Code:    1
    Restart Count:  4
  Warning  BackOff  4s (x6 over 2m28s)  kubelet  ... Back-off restarting failed container api in pod ...
```

Which command shows the error depends on timing. A second test sampled a crash-looping Pod every 3 seconds for 2 minutes. In 35 of 40 samples, the status was `Error`: the crashed container was still the latest one, so plain `kubectl logs` printed its output and `--previous` failed with `unable to retrieve container logs`. Just after a restart, `--previous` was the one that worked. Run both.

**A command that doesn't exist in the image:**

```text
$ kubectl get pod typo
typo   0/1   RunContainerError   4 (43s ago)   2m31s
$ kubectl get pod typo -o jsonpath='{.status.containerStatuses[0].lastState.terminated}'
reason: StartError  exitCode: 128
message: ... exec: "/bin/serve-api": stat /bin/serve-api: no such file or directory
```

**The back-off, measured.** A container that runs `exit 1` was polled every second for 5 minutes. Its restart count rose at 1, 17, 39, 92 and 176 seconds. The gaps of 16, 22, 53 and 84 seconds follow the documented 10, 20, 40 and 80 seconds, plus a few seconds each time for the kubelet to notice the exit and start the container.

**The fix:**

```text
$ kubectl create secret generic api-db --from-literal=DATABASE_URL='postgres://app@db.internal:5432/app'
$ kubectl set env deployment/api --from=secret/api-db
$ kubectl rollout status deploy/api
deployment "api" successfully rolled out
$ kubectl get pods -l app=api
api-579d5bd5c9-z8mfl   1/1   Running   0   0s
$ kubectl logs deploy/api
starting api v2
```

In a real system, put the `envFrom` reference in the manifest kept in Git, so the next deploy doesn't lose it.

## What changes if…

**Follow-up:** “The logs show `connection refused` to the database, and then the app exits. The database had a short failover. Thirty Pods are now crash-looping with back-offs of several minutes, even though the database is back. What would you change?”

<details>
<summary>Answer</summary>

For right now: the Pods will recover by themselves as their back-off timers expire, but it can take up to 5 minutes. To speed it up, restart them deliberately, for example `kubectl rollout restart deployment/api`, in batches if a reconnect storm could overload the database.

For the design:
- **Don't exit on a transient dependency failure at start-up.** Retry the connection with backoff inside the app, and report not-ready through the readiness probe until it connects. The Pod then stays up, out of the Service, and becomes ready by itself as soon as the database returns.
- **Exit only on configuration errors that won't fix themselves**, such as a missing required variable. Those *should* crash loudly.
- **Keep liveness checks independent of the database**, or every Pod restarts during the next failover.

**Common mistake:** treating every start-up error as fatal. A short dependency blip turns into a fleet-wide crash loop whose back-off timers outlast the original problem.

</details>

## Practice and references

**Exercise:** Create a Pod whose container runs `sh -c "echo hello; sleep 2; exit 3"` with the default restart policy. After about a minute, what do `kubectl get pod`, `kubectl logs --previous` and the Last State exit code show? Would `restartPolicy: OnFailure` change anything? What about `Never`?

<details>
<summary>Answer key</summary>

With the default `restartPolicy: Always`, the restart count rises and the status cycles through `Running`, `Error` and `CrashLoopBackOff`. In a real run after 60 seconds, it showed `Error` with 3 restarts and exit code `3`. Plain `kubectl logs` printed `hello`; `--previous` printed `hello` only in the moments just after a restart.

`OnFailure` behaves the same here, because exit code 3 is a failure; it only differs when the container exits 0, which counts as success and isn't restarted. The real run matched: 3 restarts. With `Never`, the container isn't restarted: the Pod ended in phase `Failed`, with 0 restarts and exit code 3.

This matches the restart policy rules in the Pod lifecycle docs. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Pod lifecycle: container restarts](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/) — Reading goal: learn the back-off timings, restart policies and why CrashLoopBackOff isn't a phase.
- Official: [Debug running Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-running-pod/) — Reading goal: use `logs --previous`, `describe` and ephemeral debug containers.
- Official: [Determine the reason for Pod failure](https://kubernetes.io/docs/tasks/debug/debug-application/determine-reason-pod-failure/) — Reading goal: read termination messages and exit codes.
- Official: [kubectl logs](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_logs/) — Reading goal: check the `--previous` flag and options for multi-container Pods.
- Study: [Debug Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) — Reading goal: practise a step-by-step Pod debugging checklist.

**Related:** [F-035 failing readiness probe](F-035-kubernetes-failing-readiness-probe.md) · [F-033 subprocess and exit codes](F-033-python-subprocess-safely-and-exit-codes.md)
