# S-037 · Spreading Pods across zones with topology spread constraints

> “Last month a single availability zone went down and our checkout service went with it, even though it had six replicas. How would you design scheduling so a zone outage can't take out a service, and what are the traps?”

**ID:** S-037 · **Band:** Senior · **Technology:** Kubernetes · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Reliability, Architecture · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **Replicas aren't resilience unless they're spread.** By default, the scheduler can put all six on nodes in one zone.
- **`topologySpreadConstraints`** with `topologyKey: topology.kubernetes.io/zone` and `maxSkew: 1` keep zones balanced.
- **You choose `DoNotSchedule` or `ScheduleAnyway` deliberately**, knowing a hard rule can leave Pods Pending and a soft rule can silently pile up.
- **You know the traps:** the scheduler only knows zones that currently have nodes (hence `minDomains`), nodes without the label are skipped, and spreading isn't maintained after scale-down.
- **The rest of the design:** enough capacity in each zone to absorb a lost zone, PDBs, zonal storage, and traffic routing.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Six replicas only help if they're in different failure domains. Without constraints, the scheduler scores nodes on resources and other factors, and it can end up putting most or all of them in one zone. That's likely what happened.

I'd add a topology spread constraint: `topologyKey: topology.kubernetes.io/zone`, `maxSkew: 1`, and a label selector matching the app. With three zones and six replicas, that means two per zone. For a critical service I'd use `whenUnsatisfiable: DoNotSchedule`, so the rule is enforced, and I'd monitor for Pending Pods. For less critical ones, `ScheduleAnyway` makes it a preference.

There are traps. The scheduler only knows the zones that currently have nodes. If one zone's node group has scaled to zero, or a zone is down, the scheduler sees two zones and happily balances across those. `minDomains: 3` fixes that for hard constraints: if fewer than three zones are eligible, it treats the minimum as zero, so it won't overfill the zones it can see. Nodes missing the zone label are ignored entirely. And spreading is only applied at scheduling time, so a scale-down can leave things lopsided; a descheduler can rebalance.

Spreading is only half of it. Each zone needs spare capacity to take a third more load when one zone is lost, or the surviving Pods overload. Add a PDB, remember that zonal disks pin stateful Pods to their zone, and check that load balancers route around a dead zone.”

</details>

## How it works and why

**The constraint.**

```yaml
topologySpreadConstraints:
- maxSkew: 1
  topologyKey: topology.kubernetes.io/zone
  whenUnsatisfiable: DoNotSchedule   # or ScheduleAnyway
  minDomains: 3                      # optional, only with DoNotSchedule
  labelSelector: {matchLabels: {app: checkout}}
```

- **`maxSkew`:** the largest allowed difference between the number of matching Pods in a domain and the global minimum. The docs' example: zones with 2, 2 and 1 Pods have a global minimum of 1.
- **`whenUnsatisfiable`:** `DoNotSchedule`, the default, refuses to place a Pod that would break the skew. `ScheduleAnyway` places it anyway and only prefers nodes that reduce the skew.
- **`minDomains`:** the minimum number of eligible domains. If fewer exist, the global minimum is treated as 0, so each domain can only take `maxSkew` Pods.
- **`topologyKey`:** a node label. `topology.kubernetes.io/zone` is the well-known label that cloud providers set.

**Limits from the docs.**
- The scheduler only considers nodes that have all the constraint's topology keys. Nodes missing them are bypassed.
- The scheduler has no prior knowledge of all zones: they come from the existing nodes. If a node group scales to zero, that zone isn't considered until it has a node again.
- Nothing keeps the constraint satisfied when Pods are removed. Scaling down can leave an uneven spread, and a tool such as the Descheduler can rebalance.

**Capacity for N−1.** With three zones, losing one removes a third of the Pods, so the remaining two zones need headroom for half as much load again, both in Pod replicas, often handled by the Horizontal Pod Autoscaler, and in node capacity for the extra Pods.

The diagram shows six replicas spread across three zones, and the path traffic takes when one zone fails.

```mermaid
flowchart LR
  LB["Load balancer<br/>health checks per zone"] -->|"healthy"| A["zone-a<br/>2 Pods"]
  LB -->|"healthy"| B["zone-b<br/>2 Pods"]
  LB -.->|"zone down:<br/>stops routing"| C["zone-c<br/>2 Pods"]
  S["Scheduler<br/>maxSkew 1, minDomains 3"] -->|"places replacements"| A
  S -->|"places replacements"| B
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  class A,B ok
  class C bad
  class LB,S ctrl
```

With `minDomains: 3`, the scheduler won't stack all six replicas into zones a and b while zone c is down. Some replacements stay Pending instead. That's the intended trade-off: capacity for the lost zone has to come from replicas you planned in advance, not from overfilling the survivors.

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. The node is labelled `topology.kubernetes.io/zone=zone-a`, simulating a cluster where only one zone has nodes, as after an outage or a node group scaled to zero. Three Deployments, each with 3 replicas, `maxSkew: 1` on the zone key:

```text
== spread-plain (DoNotSchedule):               3 Running
== spread-min   (DoNotSchedule, minDomains 3):  1 Running, 2 Pending
== spread-soft  (ScheduleAnyway):              3 Running
$ kubectl describe pod <spread-min-pending-pod> | grep FailedScheduling
  Warning  FailedScheduling  default-scheduler  0/1 nodes are available: 1 node(s) didn't match pod topology spread constraints. ...
```

What this shows:
- **Without `minDomains`**, the scheduler saw one zone and put all 3 replicas there. A plain hard constraint did nothing to protect against "all in one zone" when only one zone was visible.
- **With `minDomains: 3`**, only one domain was eligible, so the global minimum was treated as 0 and the zone could only take `maxSkew` = 1 Pod. The other two stayed Pending until more zones appear.
- **`ScheduleAnyway`** placed everything.

**A node without the zone label.** After removing the label and scaling to 4 replicas, the hard-constraint Deployment's new Pod stayed Pending with `didn't match pod topology spread constraints (missing required label)`. The `ScheduleAnyway` Deployment scheduled all 4.

## What changes if…

**Follow-up:** “After adding `DoNotSchedule` with `minDomains: 3`, a deploy during a zone outage left a third of the new Pods Pending, and someone wants to switch everything to `ScheduleAnyway`. What do you advise?”

<details>
<summary>Answer</summary>

The Pending Pods are the constraint working: they refuse to concentrate the service in the surviving zones. Whether that's right depends on what matters more during an outage, strict spread or full replica count.

My advice:
- **Size for N−1 up front.** If losing a zone must leave enough capacity, run enough replicas that two zones' worth handle peak load, for example 9 instead of 6 across three zones. Then Pending Pods in the dead zone don't matter.
- **Keep hard spreading for critical services**, and make the Pending alerts outage-aware, so they don't page anyone for an already-known zone failure.
- **Use `ScheduleAnyway` for services where count matters more than placement**, such as batch workers, accepting that they may pile into one zone.
- **Combine both:** a hard constraint across zones and a soft one across nodes (`kubernetes.io/hostname`), so Pods spread across machines within a zone as well.
- **Rebalance after recovery**, with a descheduler or a rollout restart, because the scheduler won't move running Pods back.

**Common mistake:** switching to `ScheduleAnyway` everywhere because of one outage. The next outage then finds services concentrated in one zone again, which is the original incident.

</details>

## Practice and references

**Exercise:** A Deployment has 7 replicas across three zones, `maxSkew: 1` and `DoNotSchedule`. (1) What distributions are allowed? (2) Zone C loses all its nodes, and those Pods are recreated. Where do they go without `minDomains`, and with `minDomains: 3`? (3) What happens when you later scale down to 3 replicas?

<details>
<summary>Answer key</summary>

1. The only allowed distribution is **3, 2, 2** in some order: the most loaded zone can be at most 1 above the least loaded.
2. Say C had 2. **Without `minDomains`**, the scheduler sees only zones A and B. With A at 3 and B at 2, it places the two replacements B then A, giving 4 and 3: all 7 run, in two zones. **With `minDomains: 3`**, there are only 2 eligible domains, so the global minimum is treated as 0 and each zone may hold at most `maxSkew` = 1 matching Pod. A and B are already well above that, so both replacements stay Pending. That's the same behaviour as the 1 Running, 2 Pending result in the k3s run above, where one eligible zone could take only one Pod.
3. Scaling down removes Pods without considering the spread, so you might end with 2, 1, 0 or 3, 0, 0. The docs list this as a known limitation; use a descheduler or a rollout restart to rebalance.

This is a paper exercise based on a local k3s run, with no cost.

</details>

**References**

- Official: [Pod topology spread constraints](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/) — Reading goal: learn `maxSkew`, `minDomains`, `whenUnsatisfiable` and the known limitations.
- Official: [Well-known labels, annotations and taints](https://kubernetes.io/docs/reference/labels-annotations-taints/) — Reading goal: find `topology.kubernetes.io/zone` and how it's set.
- Official: [Running in multiple zones](https://kubernetes.io/docs/setup/best-practices/multiple-zones/) — Reading goal: see the cluster-level considerations for zones, storage and networking.
- Official: [Disruptions](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/) — Reading goal: pair spreading with PDBs.
- Study: [Descheduler project](https://github.com/kubernetes-sigs/descheduler) — Reading goal: see how running Pods can be rebalanced after scale-down.

**Related:** [S-034 PDB blocks node drain](S-034-kubernetes-pdb-blocks-node-drain.md) · [P-035 Pods stuck in Pending](../02-practitioner/P-035-kubernetes-pods-stuck-pending.md)
