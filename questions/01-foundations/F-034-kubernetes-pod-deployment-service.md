# F-034 · Pod, Deployment and Service in Kubernetes: who does what?

> “A teammate ran their app with `kubectl run`, then exposed it, and it worked. After a node restart it was gone. Explain the difference between a Pod, a Deployment and a Service, and how you'd run it properly.”

**ID:** F-034 · **Band:** Foundations · **Technology:** Kubernetes · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **A Pod is the unit that runs containers.** It's disposable: nothing recreates a bare Pod when it's deleted or its node fails.
- **A Deployment keeps a desired number of identical Pods running**, through a ReplicaSet. It replaces failed Pods and rolls out new versions gradually.
- **A Service gives those changing Pods one stable name and virtual IP**, and finds them by label selector. Its EndpointSlices track the current Pod IPs.
- **Labels connect everything:** the Deployment's Pod template labels must match the Service's selector.
- **You know the commands to see it:** `kubectl get pods,rs,deploy,svc` and EndpointSlices, and you know Pods get new IPs when they're replaced.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A Pod is the smallest thing Kubernetes runs: one or more containers that share a network identity and storage. Pods are meant to be disposable. If you create one directly, as `kubectl run` does with `--restart=Never`, nothing brings it back when it's deleted or its node goes away. That's what happened to my teammate.

A Deployment is how you run a stateless app. You declare 'two replicas of this Pod template', and the Deployment creates a ReplicaSet, which keeps that number of Pods running, replacing any that disappear. When you change the image, the Deployment creates a new ReplicaSet and shifts Pods over gradually, keeping the old one for rollback.

A Service solves the other problem: every replacement Pod gets a new IP. The Service has a stable name, like `web.default.svc.cluster.local`, and a stable cluster IP. It selects Pods by label, and Kubernetes keeps its EndpointSlices up to date with the IPs of the matching, ready Pods. Clients talk to the Service, never to Pod IPs.

So the fix is a Deployment with two or more replicas and a label like `app: web`, plus a Service selecting `app: web`. Then a node restart or a crashed Pod just means a replacement Pod, and clients don't notice.”

</details>

## How it works and why

**The three objects.**

| Object | Job | What happens when a Pod dies |
| --- | --- | --- |
| Pod | Runs containers with a shared network namespace and volumes | A bare Pod is gone for good |
| Deployment, via ReplicaSet | Keeps N replicas of a Pod template; rolls out changes | The ReplicaSet creates a replacement, with a new name and IP |
| Service | Stable virtual IP and DNS name in front of Pods selected by labels | EndpointSlices drop the old IP and add the new one |

**From the Kubernetes docs.**
- **Pods:** you'll rarely create individual Pods directly, even singleton Pods, because they are designed as relatively ephemeral, disposable entities.
- **Deployments:** a Deployment provides declarative updates for Pods and ReplicaSets. You describe a desired state, and the Deployment controller changes the actual state to match it at a controlled rate. Don't manage ReplicaSets owned by a Deployment yourself.
- **Services:** Pods are created and destroyed to match the desired state, and each gets its own IP. So the set of Pods behind an application changes over time, and a Service gives clients a stable way to reach whichever Pods are current.

**Labels and selectors** are the glue. The Deployment's `spec.selector` and its Pod template labels must match. The Service's `spec.selector` picks Pods by the same labels. A typo there gives a Service with no endpoints, and connections fail even though the Pods are healthy.

The diagram shows the ownership chain and the traffic path: the Deployment owns a ReplicaSet, which owns the Pods; the Service selects the same Pods by label, and clients only see the Service.

```mermaid
flowchart LR
  D["Deployment web<br/>replicas: 2"] -->|"creates and owns"| RS["ReplicaSet<br/>web-64fc786fb9"]
  RS -->|"keeps 2 running"| P1["Pod 10.42.0.8<br/>app=web"]
  RS -->|"keeps 2 running"| P2["Pod 10.42.0.9<br/>app=web"]
  C["client Pod"] -->|"web.default.svc.cluster.local"| S["Service web<br/>10.43.184.152"]
  S -->|"selector app=web<br/>via EndpointSlice"| P1
  S -->|"selector app=web<br/>via EndpointSlice"| P2
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef pod fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef svc fill:#fef3c7,stroke:#d97706,color:#78350f
  class D,RS ctrl
  class P1,P2 pod
  class S,C svc
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker.

**Create a bare Pod, and a Deployment with a Service:**

```text
$ kubectl run solo --image=nginx:1.29-alpine --restart=Never
$ kubectl create deployment web --image=nginx:1.29-alpine --replicas=2
$ kubectl expose deployment web --port=80
$ kubectl get pods -o wide
NAME                   READY STATUS  IP
solo                   1/1   Running 10.42.0.5
web-587bcb4dcb-4p9gv   1/1   Running 10.42.0.6
web-587bcb4dcb-6kgmq   1/1   Running 10.42.0.7
$ kubectl get svc web
NAME   TYPE        CLUSTER-IP      PORT(S)
web    ClusterIP   10.43.184.152   80/TCP
$ kubectl get endpointslices -l kubernetes.io/service-name=web
NAME        ADDRESSTYPE   PORTS   ENDPOINTS
web-8blnk   IPv4          80      10.42.0.7,10.42.0.6
```

**Delete every Pod, and see what comes back:**

```text
$ kubectl delete pod solo
$ kubectl delete pod -l app=web
$ kubectl get pods -o wide            # about 12 seconds later
NAME                   READY STATUS  IP
web-587bcb4dcb-5vwn7   1/1   Running 10.42.0.8
web-587bcb4dcb-v2s58   1/1   Running 10.42.0.9
```

`solo` is gone for good. The two `web` Pods were replaced, with new names and new IPs. The Service IP is still `10.43.184.152`, the EndpointSlice now lists `10.42.0.9 10.42.0.8`, and a request from another Pod to `http://web.default.svc.cluster.local/` returned `200`.

**A rollout creates a new ReplicaSet:**

```text
$ kubectl set image deployment/web nginx=nginx:1.28-alpine
$ kubectl rollout status deployment/web
deployment "web" successfully rolled out
$ kubectl get rs -l app=web
NAME             DESIRED   CURRENT   READY
web-587bcb4dcb   0         0         0
web-64fc786fb9   2         2         2
```

The old ReplicaSet is kept at zero replicas, so `kubectl rollout undo deployment/web` can switch back to it.

## What changes if…

**Follow-up:** “The Service exists and the Pods are Running, but `curl web` from another Pod times out. What do you check first?”

<details>
<summary>Answer</summary>

Check whether the Service has any endpoints:

```text
kubectl get endpointslices -l kubernetes.io/service-name=web
kubectl get svc web -o jsonpath='{.spec.selector}'
kubectl get pods --show-labels
```

The usual causes, in order:
1. **The selector doesn't match the Pod labels**, for example `app: web` against `app: web-app`. The EndpointSlice is then empty. Fix the selector or the labels.
2. **The Pods aren't Ready.** Pods that fail their readiness probe are left out of the Service's ready endpoints, even though they show as Running.
3. **Wrong port.** The Service's `targetPort` must be the port the container actually listens on.
4. **A NetworkPolicy** is blocking traffic between the two Pods.

**Common mistake:** debugging DNS or the network first. If the EndpointSlice is empty, the Service has nowhere to send traffic, and the cause is almost always labels or readiness.

</details>

## Practice and references

**Exercise:** On any local cluster (kind, k3s or minikube), create a Deployment with 3 replicas and a Service. Change one Pod's `app` label with `kubectl label pod <name> app=debug --overwrite`. What happens to the Deployment's Pod count and to the Service's endpoints, and why?

<details>
<summary>Answer key</summary>

The relabelled Pod no longer matches the ReplicaSet's selector, so the ReplicaSet stops owning it and counts only 2 matching Pods. It creates a new Pod to get back to 3. The relabelled Pod keeps running, orphaned, with `app=debug`. The Service's selector no longer matches it either, so its IP leaves the EndpointSlice, and the new Pod's IP joins.

You end up with 4 Pods running: 3 serving traffic and 1 you can inspect without it receiving requests. This is a known debugging technique. In a real run on k3s v1.37.4, that gave 4 Running Pods, 3 addresses in the EndpointSlice, and empty `ownerReferences` on the relabelled Pod. Delete the orphaned Pod when you're done. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Kubernetes Pods](https://kubernetes.io/docs/concepts/workloads/pods/) — Reading goal: understand why Pods are disposable and rarely created directly.
- Official: [Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/) — Reading goal: see how Deployments manage ReplicaSets and roll out changes.
- Official: [Service](https://kubernetes.io/docs/concepts/services-networking/service/) — Reading goal: learn how Services give changing Pods a stable address.
- Official: [EndpointSlices](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/) — Reading goal: see how a Service tracks its current backends.
- Official: [Labels and selectors](https://kubernetes.io/docs/concepts/overview/working-with-objects/labels/) — Reading goal: understand how objects find each other by label.
- Study: [Kubernetes Basics tutorial](https://kubernetes.io/docs/tutorials/kubernetes-basics/) — Reading goal: practise deploying, exposing and scaling an app step by step.

**Related:** [F-021 run an app as a systemd service](F-021-run-an-app-as-a-systemd-service.md)
