# P-036 · The Horizontal Pod Autoscaler isn't scaling

> “We added a Horizontal Pod Autoscaler for our API, targeting 50% CPU. During yesterday's traffic spike it stayed at one replica and the service slowed down. `kubectl get hpa` shows `<unknown>/50%`. What's going on?”

**ID:** P-036 · **Band:** Practitioner · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Performance, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **`<unknown>` means the HPA has no usable metric**, so it takes no action. The reason is in `kubectl describe hpa`, under conditions and events.
- **Two classic causes:** no resource metrics API (Metrics Server isn't installed or isn't healthy), and containers with no CPU request, which leaves utilisation undefined.
- **You know the formula:** desired replicas = ceil(current replicas × current metric ÷ target). Utilisation is a percentage of the request.
- **You know its built-in brakes:** a 10% tolerance, `maxReplicas`, and a 300-second stabilisation window before scaling down.
- **You check the next layer too:** new replicas need room on nodes, or they sit Pending.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“`<unknown>` means the HPA couldn't compute the metric, so it didn't scale at all. I'd run `kubectl describe hpa` and read the `ScalingActive` condition.

The two most common reasons are these. First, there's no resource metrics API. CPU and memory metrics come from the `metrics.k8s.io` API, which is usually provided by Metrics Server, an add-on you install separately. Without it, the error says it couldn't fetch metrics from the resource metrics API, and `kubectl top` doesn't work either. Second, the containers have no CPU request. A utilisation target is a percentage of the request, so with no request the utilisation is undefined, and the HPA says `missing request for cpu`.

Once it has a metric, it works out desired replicas as current replicas times current over target, rounded up. One Pod at 150% against a 50% target means three Pods. It's capped by `maxReplicas`, and it waits five minutes of lower recommendations before scaling down, so it doesn't flap.

I'd also check that new Pods could actually be scheduled. If the nodes are full, the HPA raises the replica count but the Pods sit Pending until the node autoscaler adds capacity.”

</details>

## How it works and why

**The control loop.** Every 15 seconds by default, the controller reads the metric for the target's Pods and computes:

`desiredReplicas = ceil(currentReplicas × currentMetricValue ÷ desiredMetricValue)`

If the ratio is within the tolerance of 1.0, 0.1 by default, it does nothing. For a utilisation target, `currentMetricValue` is the average CPU use as a percentage of the Pods' CPU request.

**Why it shows `<unknown>`.**

| `describe hpa` message | Cause | Fix |
| --- | --- | --- |
| `unable to fetch metrics from resource metrics API: the server could not find the requested resource` | No `metrics.k8s.io` API: Metrics Server missing | Install Metrics Server, or your platform's equivalent |
| `the server is currently unable to handle the request` | Metrics Server installed but not ready | Check its Pod, logs and APIService |
| `missing request for cpu in container ...` | A container has no CPU request | Set CPU requests on every container |
| `no metrics returned from resource metrics API` | Metrics not collected yet for new Pods | Wait a scrape interval or two |

The docs state it directly: if containers don't have the relevant request set, utilisation for the Pod is undefined and the autoscaler takes no action for that metric.

**The brakes.**
- **`maxReplicas`:** the condition `ScalingLimited: TooManyReplicas` means it wanted more but hit the cap.
- **Scale-down stabilisation:** 300 seconds by default. The controller uses the highest recommendation from the window, so a brief dip doesn't remove Pods.
- **Scale-up** has no stabilisation window by default, so it reacts quickly.

The diagram shows the loop and where each failure breaks it.

```mermaid
flowchart LR
  P["Pods with<br/>CPU requests"] -->|"kubelet stats"| MS["Metrics Server<br/>metrics.k8s.io"]
  MS -->|"every 15 s"| H["HPA controller<br/>ceil(n × current ÷ target)"]
  H -->|"set replicas"| D["Deployment"]
  D -->|"new Pods"| P
  X1["No Metrics Server"] -.->|"breaks"| MS
  X2["No CPU request"] -.->|"utilisation undefined"| H
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class P,D ok
  class MS,H ctrl
  class X1,X2 bad
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker, using the `registry.k8s.io/hpa-example` image from the Kubernetes HPA walkthrough. Metrics Server was not installed at first.

**Failure 1: no metrics API.**

```text
$ kubectl autoscale deployment cpuapp --cpu=50% --min=1 --max=5
$ kubectl get hpa cpuapp
NAME     REFERENCE           TARGETS              MINPODS   MAXPODS   REPLICAS
cpuapp   Deployment/cpuapp   cpu: <unknown>/50%   1         5         1
$ kubectl describe hpa cpuapp
  ScalingActive  False   FailedGetResourceMetric  the HPA was unable to compute the replica count: failed to get cpu
  utilization: unable to get metrics for resource cpu: unable to fetch metrics from resource metrics API: the server
  could not find the requested resource ...
```

**Failure 2: Metrics Server installed (v0.9.2), but no CPU request.** `kubectl top pods` now worked, showing `1m` CPU, yet the HPA still said `<unknown>`:

```text
  ScalingActive  False   FailedGetResourceMetric  the HPA was unable to compute the replica count: failed to get cpu
  utilization: missing request for cpu in container hpa-example of Pod cpuapp-6c4c789b55-l8d98
```

**Fix and load test:**

```text
$ kubectl set resources deploy cpuapp --requests=cpu=200m --limits=cpu=500m
$ kubectl get hpa cpuapp                     # TARGETS cpu: 0%/50%
$ kubectl run load --image=busybox:1.37 -- sh -c 'while true; do wget -q -O- http://cpuapp >/dev/null; done'
t=30s   cpu: 144%/50%   replicas 1
t=60s   cpu: 129%/50%   replicas 5
t=90s   cpu: 83%/50%    replicas 5
$ kubectl describe hpa cpuapp
  ScalingLimited  True    TooManyReplicas   the desired replica count is more than the maximum replica count
  Normal  SuccessfulRescale  New size: 3; reason: cpu resource utilization (percentage of request) above target
  Normal  SuccessfulRescale  New size: 5; reason: cpu resource utilization (percentage of request) above target
```

**Scale-down after the load stopped:** CPU showed `0%` about 90 seconds after the load Pod was deleted. The HPA stayed at 5 replicas until about 360 seconds, then went to 2 and then 1, with the reason `All metrics below target`. That matches the 300-second stabilisation window plus metric lag.

## What changes if…

**Follow-up:** “The HPA now works, but every morning at 09:00 traffic jumps 5× in a minute, and users see slow responses for several minutes while it catches up. What can you do?”

<details>
<summary>Answer</summary>

The HPA is reactive: it needs the metric to rise, then new Pods must be scheduled, pull images and pass readiness. Options, roughly in order of effort:

- **Raise `minReplicas` before the known peak**, with a scheduled job or a tool that changes it on a timetable, and lower it afterwards.
- **Tune `behavior.scaleUp`**: allow larger steps, such as 100% or a fixed number of Pods every 15 seconds, so it reaches the target in one or two steps.
- **Lower the target utilisation**, for example 50% to 40%, to keep more headroom, at a cost.
- **Make Pods start faster:** smaller images, images already cached on nodes, and an accurate readiness probe.
- **Make sure there's node capacity**, because the node autoscaler adds minutes. Some teams overprovision with low-priority placeholder Pods that are preempted to free space instantly; the Kubernetes docs describe this pattern.
- **Scale on a better signal**, such as requests per second or queue length through custom or external metrics, which rise before CPU does.

**Common mistake:** shortening the scale-down stabilisation window to "react faster". That affects scaling down, not up, and it makes the HPA remove Pods between bursts, which makes the next burst worse.

</details>

## Practice and references

**Exercise:** The HPA targets 50% CPU, with `maxReplicas: 5`. Using the formula, predict each step: (1) 1 replica at 144% utilisation; (2) then 3 replicas at 129%. Then explain why it stayed at 5 replicas while utilisation was still 83%.

<details>
<summary>Answer key</summary>

1. ceil(1 × 144 ÷ 50) = ceil(2.88) = **3**.
2. ceil(3 × 129 ÷ 50) = ceil(7.74) = **8**, capped at `maxReplicas` = **5**.

At 5 replicas and 83%, the formula wants ceil(5 × 83 ÷ 50) = 9, but the cap holds it at 5, and the HPA reports `ScalingLimited: True, TooManyReplicas`. In the real run on k3s v1.37.4, the events showed exactly `New size: 3` and then `New size: 5`. Utilisation stayed well above target, so either raise `maxReplicas`, if the nodes and downstream dependencies can take it, or make each Pod handle more load. The 83% is measured against the 200m request: each Pod used about 166m, under its 500m limit. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Horizontal Pod Autoscaling](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/) — Reading goal: learn the algorithm, tolerance, stabilisation and the need for requests.
- Official: [HorizontalPodAutoscaler walkthrough](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale-walkthrough/) — Reading goal: repeat the CPU load test step by step.
- Official: [Resource metrics pipeline](https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/) — Reading goal: understand how Metrics Server provides `metrics.k8s.io`.
- Official: [Resource management for Pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) — Reading goal: see how CPU requests are set.
- Official: [Overprovision node capacity for a cluster](https://kubernetes.io/docs/tasks/administer-cluster/node-overprovisioning/) — Reading goal: see how placeholder Pods keep spare capacity ready.
- Study: [Metrics Server project](https://github.com/kubernetes-sigs/metrics-server) — Reading goal: check requirements and the intended use of Metrics Server.

**Related:** [F-038 requests, limits and OOMKilled](../01-foundations/F-038-kubernetes-requests-limits-oomkilled.md) · [P-035 Pods stuck in Pending](P-035-kubernetes-pods-stuck-pending.md)
