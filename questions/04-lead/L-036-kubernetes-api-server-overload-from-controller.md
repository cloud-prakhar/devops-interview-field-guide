# L-036 · A new controller is overloading the Kubernetes API server: lead the incident

> “Twenty minutes after another team rolled out a new in-house operator, `kubectl` from the SRE team started timing out, several controllers logged ‘429 Too Many Requests’, and deployments across the shared cluster stalled. The operator team says their code ‘only reads’. You're the incident lead. What do you do now, and what changes afterwards so one team's controller can't do this to everyone?”

**ID:** L-036 · **Band:** Lead · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Reliability, Performance · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Restore the shared control plane first.** Scale the suspect operator to zero, or isolate it, before arguing about root cause. "Only reads" doesn't mean cheap: repeated full LIST calls are among the most expensive things you can ask of the API server.
- **Evidence, not guesses.** Use the API Priority and Fairness (APF) metrics (`apiserver_flowcontrol_rejected_requests_total`, `..._dispatched_requests_total`, `..._request_wait_duration_seconds`), `apiserver_request_total` by verb and resource, and audit logs to find who is calling what.
- **Understand APF.** Requests are classified by FlowSchema into priority levels. Each level gets a share of the server's concurrency, and excess load is queued or rejected with 429 inside *that* level. A FlowSchema for the noisy client contains the damage. It doesn't make the API server's CPU free.
- **The fix is in the client.** Use informers (list once, then watch) instead of polling LISTs, use pagination for large lists, and back off on 429.
- **Lead-level follow-through:**
  - a blameless review;
  - an admission and review standard for controllers that run on the shared cluster;
  - APF guardrails per tenant;
  - an alert on rejected requests and an API latency objective, owned by the platform team.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd treat it as a control-plane incident affecting every tenant, so I'd declare it, take incident lead, and pull in someone from the operator team and someone from the platform team.

First ten minutes: confirm and contain. The timing points at the new operator, and that's a cheap, reversible test, so I'd ask its owners to scale it to zero while we watch the API server metrics. If they can't, an admin can. Cluster-admin credentials are in the exempt priority level, so we can still act even when other levels are saturated. If 429s and latency drop within a minute or two, we have strong evidence and the cluster is recovering.

Then the evidence. I'd look at `apiserver_flowcontrol_rejected_requests_total` and `dispatched_requests_total` by flow schema and priority level. Controllers running in Pods normally land in the `service-accounts` FlowSchema and the `workload-low` level, which they share with every other in-cluster controller. That's why one operator can make everyone's controllers see 429s. `apiserver_request_total` shows which verb and resource spiked, and audit logs at Metadata level show which user and how often. Here I'd expect thousands of full LISTs of a large resource, because the operator polls instead of watching.

If we need the operator running before it's fixed, I'd isolate it with a dedicated FlowSchema that matches its ServiceAccount and sends it to a small priority level. It then queues and gets 429s inside its own budget, and everyone else's share is protected. I'd be clear that this protects other tenants' fairness, not the API server's CPU or etcd. A retry loop that ignores 429 still burns cycles.

Afterwards, a blameless review. The fix in the operator is to use informers, so it lists once and then watches, to paginate any large list, and to back off on 429. The platform fix is a short standard for any controller on the shared cluster: a load review, client rate limits, a FlowSchema per tenant controller, and an alert on rejected requests and API latency. The platform team owns that.”

</details>

## How it works and why

**Why "only reads" can take down a cluster.** Every LIST makes the API server fetch, convert and serialise every matching object. In the lab below, one LIST of 1,500 ConfigMaps returned about 10.5 MB. A controller that polls that in a loop, across several replicas, makes the API server do this hundreds of times a second. Writes are not the only expensive requests.

**API Priority and Fairness, in brief** (stable since Kubernetes v1.29, enabled by default):

- **Total concurrency.** The kube-apiserver flags `--max-requests-inflight` (default 400) and `--max-mutating-requests-inflight` (default 200) are summed. The sum is divided among priority levels in proportion to their nominal concurrency shares. Each unit of concurrency is a *seat*.
- **Classification.** Each request is matched to a FlowSchema, the one with the lowest `matchingPrecedence` that matches. The FlowSchema names a PriorityLevelConfiguration. Its distinguisher (for example `ByUser`) splits the level's traffic into flows.
- **Queuing.** When a level is at its limit, requests wait in queues chosen by shuffle sharding, which insulates low-intensity flows from high-intensity ones. When the queues are full, the server returns HTTP 429. A level with `type: Reject` returns 429 at once.
- **Default classification:**
  - `system:masters` → `exempt`, never limited;
  - most in-Pod controllers → `service-accounts` → `workload-low`;
  - interactive non-privileged users → `global-default`.
- **Watch and LIST:**
  - Some long-running requests, such as exec and log tailing, are not subject to APF.
  - Watch requests are subject to APF but occupy one seat only during their initial burst of notifications.
  - LIST requests that the server estimates will return many objects can occupy several seats.

**What APF does and doesn't do.** It shares out *concurrency*, so a misbehaving flow can't take every seat. It doesn't reduce CPU, memory or etcd load from the requests it does admit, and turning a request away still costs something. That's why isolation buys time, and the client fix ends the incident.

**Signals.** The APF page lists the metrics to check for rejections:
- `apiserver_flowcontrol_rejected_requests_total` with `reason` `queue-full`, `concurrency-limit`, `time-out` or `cancelled`;
- `apiserver_flowcontrol_current_inqueue_requests`;
- `apiserver_flowcontrol_request_wait_duration_seconds`;
- `apiserver_flowcontrol_priority_level_seat_utilization`.

APF metrics show the flow schema, not the individual user. Audit logs at `Metadata` level record the requesting user, timestamp, resource and verb, which is how you name the client.

The diagram shows the request path during the incident and where the isolation FlowSchema changes it.

```mermaid
flowchart LR
  OP["new operator<br/>(polls full LIST)"] -->|"thousands of LISTs"| FS{"FlowSchema<br/>match"}
  CT["other teams'<br/>controllers"] -->|"normal LIST/WATCH"| FS
  SRE["SRE kubectl<br/>(non-admin)"] -->|"get, describe"| FS
  ADM["cluster-admin<br/>(system:masters)"] -->|"scale operator to 0"| EX["exempt level:<br/>never queued"]
  FS -->|"default: service-accounts"| WL["workload-low level<br/>shared by all in-Pod controllers"]
  FS -->|"after fix: noisy-tool FlowSchema"| TINY["small dedicated level:<br/>queue then 429"]
  FS -->|"global-default"| GD["global-default level"]
  WL -->|"seats exhausted: queue, 429"| API["API server CPU,<br/>memory, etcd"]
  TINY -->|"bounded share"| API
  GD --> API
  EX --> API
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef neutral fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class OP bad
  class TINY,EX good
  class CT,SRE,ADM,GD,API neutral
  class WL,FS warn
```

## Worked example

**Lab** (real runs, 2026-12-23, single-node k3s v1.37.4, Kubernetes 1.37). I created 1,500 ConfigMaps in a namespace `lab` and two ServiceAccounts with the `view` role:
- `noisy` plays the operator;
- `reader` plays another team's controller, paginating a LIST with `limit=500`.

The flood is 40 parallel `curl` loops of full, unpaginated LISTs for 30 seconds, with no backoff.

**1. Default nominal seats per level** on this server, from `apiserver_flowcontrol_nominal_limit_seats`, with the custom `tiny` level present:

```text
catch-all 13 · global-default 49 · leader-election 25 · node-high 98 · system 74
workload-high 98 · workload-low 244 · tiny 3 · exempt 0
```

They sum to 604: the default 400 + 200 split by shares, with each level rounded up.

**2. Isolated: the noisy ServiceAccount is routed to a tiny level.** The test used this configuration:

```yaml
apiVersion: flowcontrol.apiserver.k8s.io/v1
kind: PriorityLevelConfiguration
metadata: {name: tiny}
spec:
  type: Limited
  limited:
    nominalConcurrencyShares: 1
    lendablePercent: 0
    borrowingLimitPercent: 0
    limitResponse:
      type: Queue
      queuing: {queues: 1, handSize: 1, queueLengthLimit: 5}
---
apiVersion: flowcontrol.apiserver.k8s.io/v1
kind: FlowSchema
metadata: {name: noisy-tool}
spec:
  priorityLevelConfiguration: {name: tiny}
  matchingPrecedence: 1000
  distinguisherMethod: {type: ByUser}
  rules:
  - subjects:
    - kind: ServiceAccount
      serviceAccount: {name: noisy, namespace: lab}
    resourceRules:
    - {verbs: ["*"], apiGroups: ["*"], resources: ["*"], namespaces: ["*"]}
```

```text
noisy, 30 s:     368 × 200   21,185 × 429
metric: apiserver_flowcontrol_rejected_requests_total{flow_schema="noisy-tool",priority_level="tiny",reason="queue-full"} 21185
reader (paginated, 4 pages):  baseline 0.69–0.85 s  →  during flood 2.11–2.55 s, every request 200
```

A rejected response carried `retry-after: 15` and the body `Too many requests, please try again later.` Each response also carried `x-kubernetes-pf-flowschema-uid` and `x-kubernetes-pf-prioritylevel-uid` headers, which tell a client which FlowSchema and level it hit.

The reader was never rejected, but it slowed down about three times. That's the limit of isolation on a small server: the 21,000 turned-away requests and 368 full LISTs still cost the server CPU.

**3. Not isolated: the noisy client shares `workload-low` with the reader**, which is the default. With the FlowSchema deleted:

```text
noisy, 30 s:   2,111 × 200   0 × 429
reader:        1.71–2.90 s, every request 200
```

On this server, `workload-low` had 244 seats, enough for 40 clients, so nobody got a 429. Fair queuing still kept the reader moving. The noisy client, though, pulled about 2,111 × 10.5 MB ≈ 22 GB through the API server in 30 seconds. On a production cluster with more tenants and larger objects, the shared level is where the incident shows up: every controller in `workload-low` sees 429s together.

**4. Client change: paginate (`?limit=100`) at the same tiny level.**

```text
noisy, 30 s:   3,547 × 200   18,035 × 429
```

About ten times more successful requests. In this lab every request was estimated at one seat (`apiserver_flowcontrol_work_estimated_seats` showed nothing above 1), so the gain came from each request holding its seat for less time. A client with no backoff still collected thousands of 429s. The real fix is to watch instead of polling, and to honour `Retry-After`.

**An illustrative incident timeline** (fictional times):

| Time | Event |
| --- | --- |
| 14:02 | Operator v1 rolled out with 3 replicas, each polling a full LIST of a large resource |
| 14:20 | `apiserver_flowcontrol_rejected_requests_total{priority_level="workload-low"}` climbs; deployments stall |
| 14:26 | Incident declared; admin scales operator to 0 (the admin is in the exempt level) |
| 14:28 | Rejections stop; API latency returns to baseline |
| 15:10 | Audit logs confirm the operator's ServiceAccount made 94% of LIST calls |
| Next day | Operator rewritten with informers; returns behind its own FlowSchema |

## What changes if…

**Follow-up:** “The operator team asks you to just raise the API server's limits, or give their controller its own high-priority level, so they're never throttled. What do you say?”

<details>
<summary>Answer</summary>

No to both as the fix, with reasons:
- **Raising `--max-requests-inflight`** gives every level more seats. That doesn't create CPU, memory or etcd capacity; it lets more expensive work in at once. On a server that was already struggling, that can turn 429s into timeouts or an out-of-memory restart, which is worse for everyone.
- **A high-priority level for one tenant's controller** means its next bug takes seats from other tenants first. Priority levels should reflect how critical traffic is to the cluster (node heartbeats, leader election, system controllers), not who asked loudest.
- **What I'd offer instead:**
  - help to move the operator to informers (list once, then watch);
  - a dedicated FlowSchema and a level sized to its *measured* steady-state need, so it's predictable and isolated;
  - a load test in a staging cluster before it returns.
  If they need more capacity after that, we plan it like any other capacity request, with evidence.

**Common mistake:** editing the built-in suggested FlowSchemas or priority levels without setting the `apf.kubernetes.io/autoupdate-spec: "false"` annotation. The API server keeps the suggested objects at their suggested spec and will undo the change. Prefer new objects with your own names.

</details>

## Practice and references

**Exercise:** In a local cluster (kind, k3s or minikube), create two ServiceAccounts with the `view` role. Route one to a new priority level with `nominalConcurrencyShares: 1` and a queue length of 5, using a FlowSchema. Flood LISTs from it while timing a LIST from the other. What do you expect from each, which metric proves it, and what happens if you delete the FlowSchema?

<details>
<summary>Answer key</summary>

- **The routed client** gets mostly HTTP 429 with a `Retry-After` header. `apiserver_flowcontrol_rejected_requests_total{flow_schema="<yours>",reason="queue-full"}` rises by the number of 429s, and `..._dispatched_requests_total` counts the ones that ran. In the lab above: 368 served and 21,185 rejected in 30 s.
- **The other client** isn't rejected, because it's in a different level (`workload-low` via `service-accounts`). It may still slow down, because the server's CPU is shared: 0.7 s rose to about 2.4 s in the lab.
- **Deleting the FlowSchema** puts both clients in `workload-low`. On a small lab cluster with plenty of seats, the 429s may disappear entirely, but the server does far more work (2,111 full LISTs in the lab). Fair queuing keeps the light client moving until the level's seats run out.
- **Check your own identity first** with `kubectl auth whoami`. An admin in `system:masters` is exempt from APF, so testing as admin proves nothing.
- Clean up afterwards: delete the FlowSchema, the priority level, the role bindings and the namespace.

</details>

**References**

- Official: [API Priority and Fairness](https://kubernetes.io/docs/concepts/cluster-administration/flow-control/) — Reading goal: learn how requests are classified, how seats are shared, which metrics show rejections, and the good-practice section on workload changes.
- Official: [kube-apiserver flags](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-apiserver/) — Reading goal: check the defaults of `--max-requests-inflight` and `--max-mutating-requests-inflight` and how APF sums them.
- Official: [Kubernetes API concepts: retrieving large results in chunks](https://kubernetes.io/docs/reference/using-api/api-concepts/) — Reading goal: use `limit` and `continue` to paginate a LIST.
- Official: [Auditing](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/) — Reading goal: choose an audit level that records who made each request.
- Study: [KEP-1040: Priority and Fairness for API server requests](https://github.com/kubernetes/enhancements/blob/master/keps/sig-api-machinery/1040-priority-and-fairness/README.md) — Reading goal: understand the design of shuffle sharding and fair queuing behind the docs.

**Related:** [S-039 multi-tenant namespace security](../03-senior/S-039-kubernetes-multi-tenant-namespace-security.md) · [S-035 in-place versus blue/green cluster upgrade](../03-senior/S-035-kubernetes-in-place-versus-blue-green-cluster-upgrade.md)
