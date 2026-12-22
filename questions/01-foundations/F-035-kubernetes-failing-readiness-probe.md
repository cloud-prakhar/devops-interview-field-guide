# F-035 · A deploy is stuck: new Pods are Running but never Ready

> “You deployed a new version. `kubectl get pods` shows the new Pod as `Running` but `0/1` ready, and the rollout never finishes. Customers haven't noticed yet. What's going on, and what do you do?”

**ID:** F-035 · **Band:** Foundations · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability, Networking · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Running is not Ready.** The container started, but its readiness probe is failing, so Kubernetes won't send it Service traffic.
- **Read the evidence:** the Pod's events (`Readiness probe failed: HTTP probe failed with statuscode: 404`), its conditions, and the probe definition compared with what the app actually serves.
- **Why customers haven't noticed:** the rolling update's `maxUnavailable` keeps old, ready Pods serving while the new one waits. A new Deployment with no ready Pods would be a full outage.
- **Fix safely:** roll back (`kubectl rollout undo`) to restore the last good version, then correct the probe or the app and deploy again.
- **Know the timer:** `progressDeadlineSeconds` (default 600) marks the rollout as failed, but the Deployment doesn't roll itself back.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“`Running` with `0/1` ready means the container started but its readiness probe is failing. Kubernetes keeps that Pod out of the Service's ready endpoints. That's also why customers are fine: the Deployment's rolling update only takes down 25% of Pods by default, and it won't remove more old Pods until new ones become ready. So the old version is still serving.

I'd look at the Pod's events first: `kubectl describe pod` on the new Pod, or `kubectl get events` filtered to it. A line like `Readiness probe failed: HTTP probe failed with statuscode: 404` tells me the probe is hitting a path the app doesn't serve. Then I'd compare the probe in the Deployment, path and port, with what the app exposes, for example by running `wget` against that path from inside the container.

To stop the risk, I'd run `kubectl rollout undo deployment/shop`. The broken ReplicaSet scales to zero, and the rollout completes on the old version. Then fix forward: either the probe path was changed by mistake, or the new version moved its health endpoint. Correct whichever is wrong and redeploy.

If nobody acts, after `progressDeadlineSeconds`, 600 seconds by default, the Deployment reports `ProgressDeadlineExceeded`. Kubernetes doesn't roll back on its own, so CI should check `kubectl rollout status` and fail the pipeline.”

</details>

## How it works and why

**What readiness means.** The Kubernetes probes page says readiness probes determine when a container is ready to accept traffic. If the readiness probe fails, the EndpointSlice controller removes the Pod's IP from the EndpointSlices of all Services that match the Pod. In the test below, the address stayed listed with the condition `ready=false`, and Services didn't route to it. Readiness probes run for the container's whole life. Restarting is the liveness probe's job: the docs say the kubelet restarts a container that fails its liveness probe. A Pod whose readiness probe failed every 2 seconds for 45 seconds still showed 0 restarts in a test.

**HTTP probe success.** An `httpGet` probe succeeds for status codes from 200 to 399. A 404 or 500 is a failure, and so is "connection refused" while the app is still starting.

**Why the rollout stalls safely.** A RollingUpdate Deployment has `maxSurge` and `maxUnavailable`, both 25% by default. With 3 replicas, it can add 1 new Pod but must keep 3 available. It won't scale down an old Pod until a new one is ready, so a never-ready new Pod freezes the rollout with all old Pods still serving.

**When it becomes an outage.**

| Situation | Effect |
| --- | --- |
| Rolling update of an existing Deployment | Stalls; old Pods keep serving |
| New Deployment, or all old Pods gone | No ready endpoints; connections to the Service fail |
| `strategy: Recreate` | Old Pods are deleted first, so it's an outage until new Pods are ready |

**Progress deadline.** `spec.progressDeadlineSeconds` defaults to 600. When it's exceeded, the Deployment's `Progressing` condition becomes `False` with reason `ProgressDeadlineExceeded`. The controller keeps retrying, but it doesn't roll back.

The diagram follows the stuck rollout: the new Pod's probe fails, so it never joins the Service, the rollout can't remove old Pods, and the old version keeps carrying traffic.

```mermaid
flowchart LR
  N["new Pod<br/>Running 0/1"] -->|"GET /healthz → 404"| F["readiness: fail"]
  F -->|"endpoint ready=false"| S["Service shop"]
  F -->|"no new ready Pod"| R["rollout waits<br/>maxUnavailable 25%"]
  R -->|"keeps"| O["3 old Pods<br/>Ready 1/1"]
  O -->|"ready endpoints"| S
  S -->|"traffic"| U["users: fine, for now"]
  R -->|"after progressDeadlineSeconds"| X["ProgressDeadlineExceeded<br/>(no automatic rollback)"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef wait fill:#fef3c7,stroke:#d97706,color:#78350f
  class N,F,X bad
  class O,S,U ok
  class R wait
```

## Worked example

All real runs on a local k3s cluster (Kubernetes v1.37.4).

**A healthy Deployment `shop`** with 3 replicas, a Service, and a readiness probe on `/`. Then the probe path was changed to `/healthz`, which nginx doesn't serve:

```text
$ kubectl patch deploy shop --type=json \
    -p='[{"op":"replace","path":"/spec/template/spec/containers/0/readinessProbe/httpGet/path","value":"/healthz"}]'
$ kubectl get pods -l app=shop            # 40 seconds later
shop-5c54d785c8-4g4sf   0/1   Running
shop-68d77f5dfd-c2dvd   1/1   Running
shop-68d77f5dfd-kbphk   1/1   Running
shop-68d77f5dfd-rj6wv   1/1   Running
$ kubectl get deploy shop
NAME   READY   UP-TO-DATE   AVAILABLE
shop   3/3     1            3
```

**The evidence on the new Pod:**

```text
$ kubectl get events --field-selector involvedObject.name=shop-5c54d785c8-4g4sf
Warning   Unhealthy   1    Readiness probe failed: Get "http://10.42.0.20:80/healthz": dial tcp 10.42.0.20:80: connect: connection refused
Warning   Unhealthy   11   Readiness probe failed: HTTP probe failed with statuscode: 404

$ kubectl exec shop-5c54d785c8-4g4sf -- wget -qO- http://127.0.0.1/ | head -c 40
<!DOCTYPE html>
<html>
<head>
<title>Welcome
$ kubectl get endpointslices -l kubernetes.io/service-name=shop ...
10.42.0.17 ready=true
10.42.0.19 ready=true
10.42.0.18 ready=true
10.42.0.20 ready=false
```

The app works on `/`; only the probe's path is wrong. The first failure was "connection refused" while nginx started, then 404 on every later check.

**The deadline, then the rollback** (progress deadline shortened to 60 s for the test):

```text
$ kubectl get deploy shop -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.reason}{"\n"}{end}'
Available=True MinimumReplicasAvailable
Progressing=False ProgressDeadlineExceeded
$ kubectl rollout status deploy/shop
error: deployment "shop" exceeded its progress deadline
$ kubectl rollout undo deploy/shop
$ kubectl rollout status deploy/shop
deployment "shop" successfully rolled out
```

**The outage case:** a new Deployment `fresh` with the same wrong probe never had a ready Pod. A request to its Service from another Pod failed immediately:

```text
curl: (7) Failed to connect to fresh port 80 after 1 ms: Could not connect to server
```

## What changes if…

**Follow-up:** “The app genuinely takes 90 seconds to warm its cache before it can serve. The readiness probe fails during that time, and someone wants to add a liveness probe on the same endpoint. Good idea?”

<details>
<summary>Answer</summary>

Not on the same terms. Readiness failing during warm-up is correct: it keeps traffic away until the app can serve. A liveness probe on that endpoint, with ordinary timings, would *restart* the container during warm-up, and it might never finish starting: a restart loop.

Instead:
- **Use a startup probe** for slow starts. Kubernetes holds off the liveness and readiness probes until the startup probe succeeds. Set `failureThreshold × periodSeconds` to cover the worst-case start, for example 30 × 5 s = 150 s.
- **Keep liveness simple**, for example "is the process responsive?", rather than checking dependencies like the database. Otherwise a database blip restarts every Pod at once.
- **Keep readiness meaningful**: "can this Pod serve a request right now?"

**Common mistake:** pointing readiness and liveness at the same deep health check. When a shared dependency slows down, every Pod fails liveness together and restarts, turning a slowdown into an outage.

</details>

## Practice and references

**Exercise:** On a local cluster, deploy nginx with 4 replicas and a readiness probe on `/`, then change the probe's `port` to 8080, where nothing listens. Before running it, predict: how many new Pods are created, how many old Pods remain, and what the events say. Then check.

<details>
<summary>Answer key</summary>

With 4 replicas, the defaults (`maxSurge` 25% = 1, `maxUnavailable` 25% = 1) allow 1 extra Pod above 4, and 1 Pod below 4 to be unavailable. The rollout creates new Pods, but the 8080 probe never passes. You'll see up to 2 new Pods `0/1 Running`, and at least 3 old Pods still `1/1`, because the Deployment won't go below 3 available. The events say `Readiness probe failed: Get "http://<pod-ip>:8080/": dial tcp <pod-ip>:8080: connect: connection refused`.

Kubernetes rounds `maxSurge` up and `maxUnavailable` down. A real run on k3s v1.37.4 gave the new ReplicaSet 2 Pods at `0/1` and the old one 3 Pods at `1/1`, with the event `Readiness probe failed: Get "http://10.42.0.29:8080/": dial tcp 10.42.0.29:8080: connect: connection refused`. Fix it with `kubectl rollout undo`. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Liveness, readiness and startup probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/) — Reading goal: understand what each probe does and what happens when it fails.
- Official: [Configure liveness, readiness and startup probes](https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/) — Reading goal: set probe timings, including startup probes for slow apps.
- Official: [Deployments: rolling update and progress deadline](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/) — Reading goal: learn `maxSurge`, `maxUnavailable` and `progressDeadlineSeconds`.
- Official: [kubectl rollout](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_rollout/) — Reading goal: use `status`, `history` and `undo`.
- Study: [Debug Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) — Reading goal: practise reading Pod events and conditions.

**Related:** [F-034 Pod, Deployment and Service](F-034-kubernetes-pod-deployment-service.md)
