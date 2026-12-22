# F-038 · Requests, limits and OOMKilled in Kubernetes

> “A Pod keeps restarting and `kubectl describe` says `OOMKilled`, exit code 137. Explain what resource requests and limits do, and what you'd change.”

**ID:** F-038 · **Band:** Foundations · **Technology:** Kubernetes · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Performance, Cost, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Requests are for scheduling; limits are enforced at run time.** The scheduler places a Pod only where the sum of requests fits the node. The kernel enforces limits.
- **Memory and CPU limits behave differently.** Going over the memory limit gets the container killed (`OOMKilled`, exit 137). Hitting the CPU limit only slows it down through throttling.
- **QoS (Quality of Service) classes:** Guaranteed, Burstable and BestEffort decide who is evicted first when a node runs short.
- **You fix OOMKilled with evidence:** measure real usage, then raise the limit or fix the leak, rather than guessing.
- **Requests drive cost**, because they reserve node capacity whether or not it's used.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Every container can set a request and a limit for CPU and memory. The request is what the scheduler uses: it only puts a Pod on a node where the requests of all the Pods there still fit. The limit is a ceiling the Linux kernel enforces through cgroups.

The two resources behave differently at the limit. CPU is compressible: a container that hits its CPU limit is throttled and just runs slower. Memory isn't: if the container goes over its memory limit, the kernel's OOM killer, the out-of-memory killer, ends the process. The container exits with 137, which is 128 plus signal 9, and Kubernetes records the reason `OOMKilled` and restarts it.

So for this Pod, I'd first check how much memory it really uses, with `kubectl top` or the metrics we keep, and whether usage grows steadily, which would suggest a leak. If the normal working set is just bigger than the limit, I raise the limit, and usually the request too, so the scheduler reserves enough. If it keeps growing, raising the limit only delays the next kill, and the leak needs fixing.

I'd also mention QoS classes. If requests equal limits for every container, the Pod is Guaranteed and is evicted last under node pressure. With no requests or limits at all it's BestEffort and goes first.”

</details>

## How it works and why

**Requests and limits compared.**

| | Request | Limit |
| --- | --- | --- |
| Used by | The scheduler, when it places the Pod | The kernel, while the container runs |
| CPU | A share of CPU reserved for the container | Hard cap: the container is throttled |
| Memory | Memory reserved on the node | Hard cap: the container may be OOM-killed |
| If you set only a limit | Kubernetes copies the limit and uses it as the request | |

CPU is measured in CPU units: `100m` ("one hundred millicpu") is 0.1 of a CPU. Memory uses bytes with suffixes such as `Mi` (mebibytes).

**From the Kubernetes docs.** The scheduler ensures that, for each resource, the sum of the requests of scheduled Pods is less than the node's capacity, even if actual usage is low. CPU limits are enforced by throttling. Memory limits are enforced by OOM kills: when a container uses more than its memory limit, the kernel may terminate it, but only when it detects memory pressure, so a container can briefly go over without being killed straight away.

**QoS classes.**
- **Guaranteed:** every container has CPU and memory requests and limits, and each limit equals its request.
- **Burstable:** not Guaranteed, but at least one container has a request or limit.
- **BestEffort:** no requests or limits at all.

When a node runs out of resources, Kubernetes evicts BestEffort Pods first, then Burstable, then Guaranteed. Separately, any container that exceeds a limit is killed and restarted by the kubelet whatever its class.

The diagram shows where each setting acts: the request at scheduling time, and the limit while the container runs.

```mermaid
flowchart LR
  P["Pod spec<br/>request 64Mi · limit 128Mi"] -->|"request: does it fit?"| SCH["Scheduler<br/>sum of requests ≤ node"]
  SCH -->|"placed"| N["Node, kubelet,<br/>cgroup memory.max"]
  N -->|"usage under limit"| OK["Running"]
  N -->|"usage over limit"| K["OOMKilled<br/>exit 137, restart"]
  N -->|"CPU at limit"| T["Throttled<br/>slower, not killed"]
  classDef spec fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class P,SCH,N spec
  class OK good
  class K bad
  class T warn
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker.

**A container that allocates 1 MiB at a time, with a 128 MiB limit:**

```yaml
resources:
  requests: {memory: 64Mi, cpu: 100m}
  limits: {memory: 128Mi, cpu: 250m}
```

```text
$ kubectl get pod hog -o custom-columns=QOS:.status.qosClass,RESTARTS:.status.containerStatuses[0].restartCount
QOS         RESTARTS
Burstable   2
$ kubectl describe pod hog
    Last State:     Terminated
      Reason:       OOMKilled
      Exit Code:    137
      Started:      Tue, 22 Dec 2026 16:20:03 +0000
      Finished:     Tue, 22 Dec 2026 16:20:06 +0000
    Restart Count:  2
$ kubectl logs hog | tail -1
112 MiB
```

The last line it printed was `112 MiB`: the Python interpreter itself used the rest of the 128 MiB. Each run lasted about 3 seconds before the kill, and the restarts then followed the CrashLoopBackOff delays.

**A CPU-bound loop with a 200m limit, for 30 seconds:**

```text
$ kubectl exec spin -- cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/cpu.stat
20000 100000
usage_usec 6044600
nr_periods 302
nr_throttled 150
throttled_usec 7678990
$ kubectl get pod spin -o jsonpath='{.status.containerStatuses[0].restartCount}'
0
```

`cpu.max` of `20000 100000` means 20 ms of CPU in every 100 ms period: the 200m limit. In about 30 seconds the container used about 6 CPU-seconds, 0.2 of a CPU, and was throttled in 150 of 302 periods. It was never restarted.

**The node's view.** `kubectl describe node` showed `cpu 300m (1%)` in requests against `250m` in limits. Total limits may be over 100 percent of the node, which is called overcommitment.

## What changes if…

**Follow-up:** “To be safe, a team sets every request to the highest usage they've ever seen. What's wrong with that?”

<details>
<summary>Answer</summary>

Requests reserve capacity whether it's used or not. If every Pod requests its peak, nodes look full to the scheduler while sitting mostly idle, so the cluster autoscaler adds nodes, and the bill grows. Pods may also go Pending because no node has that much unreserved capacity.

A better approach:
- **Set requests near typical usage**, for example a high percentile of the working set over a representative week, so nodes are packed sensibly.
- **Set the memory limit above normal peaks**, so routine spikes don't trigger OOM kills.
- **Be careful with CPU limits** on latency-sensitive services: throttling shows up as slow requests, not as errors. Many teams set a CPU request and either a generous CPU limit or none, after checking their cluster policy.
- **Review with data.** Usage metrics, or the Vertical Pod Autoscaler in its `Off` update mode, which only produces recommendations, show where requests are far from reality.

**Common mistake:** treating requests as free insurance. They are reservations that drive node count and cost.

</details>

## Practice and references

**Exercise:** Predict the QoS class of each Pod, then check with `kubectl get pod <name> -o jsonpath='{.status.qosClass}'`:

1. `hog`: requests memory 64Mi, CPU 100m; limits memory 128Mi, CPU 250m.
2. `burst`: requests memory 32Mi, CPU 50m; no limits.
3. `guar`: requests and limits both memory 32Mi, CPU 50m.

Which one is evicted first if the node runs short of memory?

<details>
<summary>Answer key</summary>

1. `hog` is **Burstable**: it has requests and limits, but they aren't equal.
2. `burst` is **Burstable**: it has requests but no limits.
3. `guar` is **Guaranteed**: every limit equals its request, for both CPU and memory.

In a real run on k3s v1.37.4, the three Pods reported exactly those classes. None of them is BestEffort, so under memory pressure the two Burstable Pods are evicted before `guar`, starting with those using more than their requests. A Pod with no requests or limits at all would be BestEffort and go first. It runs on a local cluster with no cost.

</details>

### Worked cost exercise

This exercise uses hypothetical prices: $0.20 an hour for a node with 4 CPUs and 16 GiB of memory, and 730 hours in a month.

A service runs 20 replicas, each requesting 1 CPU and 2 GiB. Real usage, measured over a week, is about 0.25 CPU and 1 GiB per replica.

- CPU is the binding resource: 20 CPUs requested means at least 5 nodes, before system overhead. At $0.20 × 730 that's $146 a node a month, so about $730 a month.
- Right-sized to 0.3 CPU and 1.25 GiB per replica, the total is 6 CPUs and 25 GiB. That fits on 2 nodes, about $292 a month.

That's a saving of about $438 a month, roughly 60%, from changing requests alone. Check memory limits and peak traffic before you apply it.

**References**

- Official: [Resource management for Pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) — Reading goal: understand how requests and limits are scheduled and enforced.
- Official: [Pod Quality of Service classes](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/) — Reading goal: learn the QoS criteria and eviction order.
- Official: [Node-pressure eviction](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/) — Reading goal: see how the kubelet chooses Pods to evict.
- Official: [Assign memory resources to containers and Pods](https://kubernetes.io/docs/tasks/configure-pod-container/assign-memory-resource/) — Reading goal: practise triggering and reading an OOM kill.
- Study: [Assign CPU resources to containers and Pods](https://kubernetes.io/docs/tasks/configure-pod-container/assign-cpu-resource/) — Reading goal: see CPU requests and limits in a hands-on task.

**Related:** [F-036 CrashLoopBackOff](F-036-kubernetes-crashloopbackoff.md) · [F-034 Pod, Deployment and Service](F-034-kubernetes-pod-deployment-service.md)
