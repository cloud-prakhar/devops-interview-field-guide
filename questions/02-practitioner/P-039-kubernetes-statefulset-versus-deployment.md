# P-039 · StatefulSet versus Deployment

> “We want to run a three-node database cluster on Kubernetes. A colleague used a Deployment with a shared volume. Why might that be wrong, and what does a StatefulSet give you instead?”

**ID:** P-039 · **Band:** Practitioner · **Technology:** Kubernetes · **Style:** Concept · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Databases, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **Deployment Pods are interchangeable;** StatefulSet Pods each have a sticky identity: a fixed ordinal name, a stable DNS name, and their own volume.
- **`volumeClaimTemplates` give each Pod its own PersistentVolumeClaim**, which follows that Pod across restarts and rescheduling.
- **Ordering:** by default, Pods are created 0, 1, 2 in order, each waiting for the one before to be ready, and removed in reverse order.
- **Safety defaults:** scaling down or deleting a StatefulSet keeps the volumes, by default.
- **A StatefulSet is not a database operator.** It doesn't do replication, failover or backups. That's the database's job, or an operator's, or a managed service's.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A Deployment treats its Pods as identical and disposable. They get random names, any of them can be replaced by a new one, and if they share a volume template they all point at the same claim. For a stateless web app, that's exactly right. For a database cluster, it's not: each member has its own data and usually its own role, like primary and replica, and peers need to find each other by a stable name.

A StatefulSet gives each Pod a sticky identity. The Pods are named `db-0`, `db-1` and `db-2`, and keep those names when they're recreated. With a headless Service, each gets a stable DNS name like `db-1.db.default.svc.cluster.local`. And with `volumeClaimTemplates`, each Pod gets its own PersistentVolumeClaim, `data-db-1`, which is reattached to the new `db-1` whenever it's replaced.

By default it also creates Pods in order and waits for each to be ready, and removes them in reverse order, which suits clustered software that needs a stable bootstrap. Scaling down or deleting the StatefulSet doesn't delete the volumes, which protects the data.

But a StatefulSet only provides identity and storage. Replication, leader election, failover and backups are still the database's job. In production I'd use a mature operator, or a managed database service if the team doesn't want to run that.”

</details>

## How it works and why

**Side by side.**

| | Deployment | StatefulSet |
| --- | --- | --- |
| Pod names | Random suffix, `web-7c9f…-x2k4p` | Ordinal, `db-0`, `db-1`, `db-2`, kept when recreated |
| Network identity | Through a Service; Pod IPs change | Per-Pod DNS name through a headless Service |
| Storage | Shared claim, or none | One PVC per Pod from `volumeClaimTemplates`, reattached to the same ordinal |
| Start and stop order | Any order, in parallel | Default `OrderedReady`: 0→N-1 to start, N-1→0 to stop |
| Typical use | Stateless services | Databases, queues, consensus systems |

**From the Kubernetes docs.**
- Unlike a Deployment, a StatefulSet keeps a sticky identity for each Pod. The Pods come from the same spec but aren't interchangeable.
- StatefulSets need a headless Service (`clusterIP: None`) for the Pods' network identity, and you must create it yourself.
- Deleting or scaling down a StatefulSet doesn't delete its volumes, for data safety. The `persistentVolumeClaimRetentionPolicy` fields `whenDeleted` and `whenScaled` default to `Retain`.
- `podManagementPolicy: Parallel` starts and stops Pods without waiting for each other, for apps that don't need the ordering.

**Why a Deployment with a shared volume is risky.** With a `ReadWriteOnce` volume, every replica is bound to the same claim. Depending on the storage, either only one Pod can mount it and the others hang, or several Pods on the same node write the same files at once, which most databases treat as corruption. Neither is a cluster.

The diagram shows how each ordinal is tied to its own claim and DNS name.

```mermaid
flowchart LR
  STS["StatefulSet db<br/>replicas: 3"] -->|"creates in order"| P0["db-0"]
  STS -->|"after db-0 Ready"| P1["db-1"]
  STS -->|"after db-1 Ready"| P2["db-2"]
  P0 -->|"mounts"| V0["PVC data-db-0"]
  P1 -->|"mounts"| V1["PVC data-db-1"]
  P2 -->|"mounts"| V2["PVC data-db-2"]
  H["Headless Service db"] -->|"db-1.db.default.svc"| P1
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef pod fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef vol fill:#fef3c7,stroke:#d97706,color:#78350f
  class STS,H ctrl
  class P0,P1,P2 pod
  class V0,V1,V2 vol
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker, using the default `local-path` StorageClass. Each Pod writes `created-by <hostname> at <time>` to `/data/id` the first time it starts, and prints the file on every start.

```yaml
apiVersion: v1
kind: Service
metadata: {name: db}
spec: {clusterIP: None, selector: {app: db}, ports: [{port: 80}]}
---
apiVersion: apps/v1
kind: StatefulSet
metadata: {name: db}
spec:
  serviceName: db
  replicas: 3
  # ... Pod template mounting "data" at /data ...
  volumeClaimTemplates:
  - metadata: {name: data}
    spec: {accessModes: [ReadWriteOnce], resources: {requests: {storage: 1Gi}}}
```

**Ordered start, one claim per Pod:**

```text
$ kubectl get pods -l app=db -o custom-columns=NAME:.metadata.name,START:.status.startTime
NAME   START
db-0   2026-12-22T17:00:19Z
db-1   2026-12-22T17:00:23Z
db-2   2026-12-22T17:00:28Z
$ kubectl get pvc
NAME        STATUS   CAPACITY   ACCESS MODES   STORAGECLASS
data-db-0   Bound    1Gi        RWO            local-path
data-db-1   Bound    1Gi        RWO            local-path
data-db-2   Bound    1Gi        RWO            local-path
```

**Stable DNS:** from another Pod, `nslookup db-1.db.default.svc.cluster.local` returned only `db-1`'s IP, `10.42.0.109`. Looking up `db` itself returned all three Pod IPs, because a headless Service has no virtual IP.

**Identity survives deletion:**

```text
$ kubectl logs db-1
created-by db-1 at 17:00:24
$ kubectl delete pod db-1
$ kubectl logs db-1                 # the replacement
created-by db-1 at 17:00:24
```

The new `db-1` had a new IP, `10.42.0.114`, but the same name and the same claim, so it found the file the first `db-1` wrote.

## What changes if…

**Follow-up:** “The database is running on a StatefulSet. The primary, `db-0`, is on a node that suddenly becomes unreachable. Will Kubernetes start a new `db-0` on another node straight away?”

<details>
<summary>Answer</summary>

Not straight away. A StatefulSet guarantees at most one Pod per identity. While the node is unreachable, Kubernetes can't confirm the old `db-0` has stopped. It might still be running and writing to its volume. Starting a second `db-0` could mean two primaries writing the same data. So the old Pod is marked for deletion, but the controller won't create the replacement until the old one is confirmed gone: the node recovers, the node object is deleted, or a human force-deletes the Pod after making sure the machine is really off.

What keeps the service available is the database's own replication: a replica such as `db-1` is promoted by the database or its operator. That's why a StatefulSet alone isn't a highly available database.

Before you force-delete, fence the old node: power it off, or detach its volume. Many cloud volumes can only be attached to one node at a time, so the new Pod can't attach the volume until it's detached from the old node.

**Common mistake:** running `kubectl delete pod db-0 --force --grace-period=0` the moment a node goes quiet. That removes the safety guarantee, and if the old node is only partitioned, not dead, you risk split-brain.

</details>

## Practice and references

**Exercise:** Scale the StatefulSet from 3 to 1 replica, then back to 3. In what order are the Pods removed, what happens to `data-db-1` and `data-db-2`, and what does the recreated `db-2` print?

<details>
<summary>Answer key</summary>

Pods are removed in reverse order, `db-2` first, then `db-1`, one at a time by default. In a real run on k3s v1.37.4, 20 seconds after `kubectl scale sts db --replicas=1`, `db-2` was `Terminating` while `db-1` was still running. The busybox `sleep` doesn't handle SIGTERM, so each Pod used the full 30-second grace period.

All three claims stayed `Bound`: the default retention policy, `whenScaled: Retain`, keeps volumes when you scale down. After scaling back to 3, the new `db-2` mounted the old `data-db-2` and printed `created-by db-2 at 17:00:28`, the file from the very first `db-2`.

Retained claims keep their storage, and its cost, until you delete them. If you really want them removed when scaling down, set `persistentVolumeClaimRetentionPolicy.whenScaled: Delete`, knowing the data goes with them. It runs on a local cluster with no cost.

</details>

**References**

- Official: [StatefulSets](https://kubernetes.io/docs/concepts/workloads/controllers/statefulset/) — Reading goal: learn sticky identity, ordering guarantees and PVC retention.
- Official: [StatefulSet basics tutorial](https://kubernetes.io/docs/tutorials/stateful-application/basic-stateful-set/) — Reading goal: practise ordered scaling and stable network identity.
- Official: [Persistent volumes](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) — Reading goal: understand claims, access modes and reclaim policies.
- Official: [Force delete StatefulSet Pods](https://kubernetes.io/docs/tasks/run-application/force-delete-stateful-set-pod/) — Reading goal: see why force deletion is risky and when it's acceptable.
- Study: [Run a replicated stateful application](https://kubernetes.io/docs/tasks/run-application/run-replicated-stateful-application/) — Reading goal: see how replication is added on top of a StatefulSet.

**Related:** [P-035 Pods stuck in Pending](P-035-kubernetes-pods-stuck-pending.md) · [F-034 Pod, Deployment and Service](../01-foundations/F-034-kubernetes-pod-deployment-service.md)
