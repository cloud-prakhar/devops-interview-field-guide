# L-039 · What SLOs should a Kubernetes platform team commit to?

> “Our platform team runs the shared Kubernetes clusters for forty product teams. Product teams have SLOs; the platform team has a dashboard full of node CPU graphs and an on-call rota that gets blamed for everything. Leadership asks you to define the platform's SLOs and an error budget policy. What do you measure, what do you promise, and what happens when the budget runs out?”

**ID:** L-039 · **Band:** Lead · **Technology:** Kubernetes · **Style:** Concept · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Reliability, Performance · **Also:** Monitoring and Observability · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **SLIs from the tenant's point of view.** Measure what product teams experience from the platform: can they deploy, do their Pods start, does traffic reach them, does DNS resolve. Node CPU isn't an SLI.
- **A small set, each with a clear good/total definition**, for example:
  - API write latency;
  - Pod startup latency, excluding image pull;
  - ingress availability for platform-owned edges;
  - DNS success;
  - deployment pipeline success for platform-caused failures.
- **Anchor on known baselines.** Kubernetes' own scalability SLOs (for example, mutating single-object API calls at p99 ≤ 1 s, stateless Pod startup at p99 ≤ 5 s excluding image pull) are a sensible starting point, tuned to your own measurements.
- **An error budget policy that changes behaviour.** When the platform's budget is spent, risky platform changes (upgrades, add-on rollouts) pause except for security fixes. A large single incident triggers a postmortem with a priority action.
- **Attribution and dependency:**
  - tenant-caused failures don't burn the platform's budget, and vice versa;
  - the platform's objectives must be tighter than what tenants promise on top of it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start by asking product teams what they need from the platform, because the platform's users are those teams, and the SLIs should be things they'd notice.

I'd pick four or five:
- **Control-plane API:** the share of single-object write calls served within one second. That's what deploys and controllers feel.
- **Pod startup:** the share of schedulable Pods whose containers start within five seconds of creation, excluding image pulls, so a team's 2 GB image doesn't count against us.
- **Ingress:** for edges the platform owns, the share of requests that weren't failed by the ingress layer itself. So 502s and 503s from the proxy count, but not a 500 returned by the app.
- **DNS:** the share of lookups that resolve successfully, from probes in every node pool.
- **Pipeline (optional):** the share of deployments that didn't fail for a platform reason, such as runner or registry outages.

Kubernetes' own scalability SLOs give sensible thresholds: p99 of one second for single-object mutating calls, five seconds for stateless Pod startup excluding image pulls. I'd measure our baseline for a month before committing to a number.

Targets: tighter than what tenants promise on top of us. If product teams commit to 99.9%, the platform can't sit at 99.5%.

The error budget policy is what makes it real. While we're within budget, upgrades and add-on rollouts go ahead on the normal schedule. When the four-week budget is spent, we pause non-urgent platform changes, except security fixes, until we're back within objective, and reliability work takes priority. Any single incident that burns more than a fifth of the budget gets a postmortem with at least one top-priority action. I'd get leadership to sign the policy in advance, so it isn't renegotiated mid-incident.

Finally, attribution: tenant-caused failures, like a crash-looping app or a bad image, don't count against the platform. That makes the numbers fair, and it ends the 'blame the platform' default.”

</details>

## How it works and why

**SLI, SLO, SLA.**
- A service level indicator (SLI) is a measured ratio of good events to valid events.
- A service level objective (SLO) is the target for that ratio over a window.
- A service level agreement (SLA) is a contract with consequences, usually looser than the SLO.

The error budget is 1 − SLO. At 99.9% over 30 days, that's 0.1%, or about 43 minutes of full outage.

**Why "from the tenant's point of view".** A platform's users are product teams and their workloads. Node CPU, etcd disk usage or controller queue depth are useful *causes* for diagnosis, but tenants don't experience them directly. An SLI should move when tenants hurt, and only then.

**Kubernetes' scalability SLOs as a baseline.** The Kubernetes SIG Scalability SLO document defines official SLIs and SLOs for a default installation, among them:

| SLI | SLO in default Kubernetes |
| --- | --- |
| Latency of mutating API calls for single objects, per (resource, verb), p99 over 5 min | ≤ 1 s, per cluster-day |
| Latency of non-streaming read-only API calls, per (resource, scope), p99 over 5 min | ≤ 1 s for a single resource; ≤ 30 s for namespace or cluster scope |
| Startup latency of schedulable stateless Pods, excluding image pull and init containers, p99 over 5 min | ≤ 5 s, per cluster-day |

These exclude virtual and aggregated resources and CustomResourceDefinitions. They are tested limits for the project, not promises to your tenants, but they tell you what a healthy cluster can do.

**Turning a percentile into a good/total ratio.** "p99 ≤ 1 s" is awkward to budget. "99% of write calls finish within 1 s" is the same idea expressed as good events over total events. You can compute it directly from the API server's `apiserver_request_duration_seconds` histogram: the `le="1"` bucket gives good events and `_count` gives the total. That's what the lab does.

**The error budget policy.** The Google SRE workbook's example policy shows the shape:
- If the service has exceeded its error budget for the preceding four-week window, all changes and releases halt except P0 issues or security fixes, until the service is back within its SLO.
- If a single incident consumes more than 20% of the error budget over four weeks, the team must run a postmortem with at least one P0 action.

For a platform, "changes" means cluster upgrades, add-on rollouts and node image changes, which are the platform's own riskiest actions. Paging on fast budget burn is covered in L-005.

The diagram shows how tenant SLOs depend on the platform SLIs, and where attribution splits the budget.

```mermaid
flowchart TB
  subgraph TENANT["product team SLOs (e.g. checkout 99.9%)"]
    T1["checkout availability"]
  end
  subgraph PLATFORM["platform SLIs (tighter targets)"]
    P1["API writes ≤ 1 s"]
    P2["Pod startup ≤ 5 s<br/>(excl. image pull)"]
    P3["ingress: not failed<br/>by the proxy"]
    P4["DNS lookups succeed"]
  end
  P1 -->|"deploys and controllers"| T1
  P2 -->|"scale-out and recovery"| T1
  P3 -->|"every request"| T1
  P4 -->|"every dependency call"| T1
  BAD["bad event"] --> ATTR{"who caused it?"}
  ATTR -->|"platform: proxy 502,<br/>API timeout, DNS failure"| PB["platform error budget"]
  ATTR -->|"tenant: app 500,<br/>crash loop, bad image"| TB["tenant error budget"]
  PB -->|"budget spent"| POL["policy: pause upgrades and<br/>add-on rollouts, except security"]
  classDef tenant fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef plat fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef attr fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef pol fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class T1 tenant
  class P1,P2,P3,P4 plat
  class BAD,ATTR,PB,TB attr
  class POL pol
```

## Worked example

**Measuring two platform SLIs on a lab cluster** (real runs, 2026-12-23, single-node k3s v1.37.4, lightly loaded).

**1. API write latency SLI** from the API server's own histogram, after creating and deleting 300 ConfigMaps:

```python
# good = le="1" bucket, total = _count, for single-object writes (scope="resource")
if L.get("verb") not in ("POST", "PUT", "PATCH", "DELETE") or L.get("scope") != "resource":
    continue
if kind == "bucket" and L.get("le") == "1": good[verb] += value
if kind == "count": total[verb] += value
```

```text
DELETE  total=    325  <=1s=    325  SLI=1.00000
PATCH   total=     86  <=1s=     86  SLI=1.00000
POST    total=    517  <=1s=    517  SLI=1.00000
PUT     total=    264  <=1s=    264  SLI=1.00000
ALL     total=   1192  <=1s=   1192  SLI=1.00000
```

The counters are cumulative since the API server started, so a real SLI uses rates over a window: `rate(..._bucket{le="1"}[5m]) / rate(..._count[5m])`, summed across all API server replicas. Here, `DELETE` with scope `namespace` (345 calls, from the collection delete) is deliberately excluded, matching the "single objects" definition.

**2. Pod startup SLI.** I created 40 Pods with an image already on the node, then compared each Pod's `creationTimestamp` with its container's `startedAt`:

```text
pods 40  distribution(s): {2.0: 31, 3.0: 9}  max 3.0  <=5s: 40
```

All 40 started within the 5-second threshold. Both timestamps have one-second resolution, so a production SLI should use the kubelet's startup-latency metrics or watch events rather than object timestamps.

**3. An error budget for the platform** (illustrative targets for a production fleet):

| SLI | SLO (28 days) | Error budget | Example budget in events |
| --- | --- | --- | --- |
| API writes within 1 s | 99.9% | 0.1% | 5,000 of 5 million writes |
| Pod startup within 5 s (excl. image pull) | 99% | 1% | 1,200 of 120,000 Pods |
| Ingress requests not failed by the proxy | 99.95% | 0.05% | 100,000 of 200 million requests |
| DNS lookups succeed (synthetic probes) | 99.95% | 0.05% | about 20 of 40,320 probes |

**4. The policy, as leadership would sign it** (illustrative):
- **Within budget:** cluster upgrades and add-on rollouts proceed in waves on the published schedule.
- **Budget spent for an SLI** (rolling 28 days): pause upgrades and add-on rollouts except security fixes, and put the top reliability item for that SLI on the current sprint. Resume when the SLI is back within objective.
- **One incident burns more than 20% of any budget:** postmortem within five working days, with at least one top-priority action.
- **Disputed attribution:** the platform lead and the tenant's lead decide together within a week, and the rule they agree is added to the attribution guide.

## What changes if…

**Follow-up:** “A product team's own SLO keeps failing, and they say it's the platform's fault. The platform's SLIs are all green. How do you work it out?”

<details>
<summary>Answer</summary>

Treat it as a gap in measurement, not a dispute:
- **Line up the timelines.** Compare the team's bad events with platform signals at the same moments: API latency, Pod startup, ingress 5xx by origin (proxy or app), DNS errors. If the team's errors cluster around platform events (node drains, upgrades, autoscaler scale-down), that's evidence.
- **Look for an SLI the platform doesn't measure.** Examples: Pod evictions during node scale-down, connection resets during ingress reloads, or throttling of noisy neighbours on shared nodes. If tenants are hurt by something no platform SLI sees, the SLI set is incomplete. Add one, such as "involuntary disruptions per 1,000 Pod-hours".
- **Check the tenant's own resilience.** That means PodDisruptionBudgets, replicas spread across zones, readiness probes and retries. A platform can be within its SLOs and still drain a node. A single-replica service will fail its SLO every time.
- **Agree attribution in writing**, so the next case is quicker.

**Common mistake:** choosing SLIs the platform team can easily measure (node CPU, control-plane uptime) instead of ones tenants experience. Dashboards stay green while users suffer, and trust in the platform falls.

</details>

## Practice and references

**Exercise:** Your platform's API write SLO is 99.9% of single-object writes within 1 s over 28 days, and you serve about 5 million writes in that window. One afternoon, during an etcd disk problem, 9,000 writes are slow over 40 minutes. How much of the budget did that use, what does the error budget policy require, and which actions would you expect in the postmortem?

<details>
<summary>Answer key</summary>

- **Budget** = 0.1% × 5,000,000 = **5,000 slow writes**. The incident used 9,000, which is **180%** of the budget. The budget is exhausted, and the 28-day SLI is now about 99.82%.
- **Policy:**
  - pause cluster upgrades and add-on rollouts except security fixes, until the rolling SLI is back within 99.9%;
  - run a postmortem, because one incident burned more than 20% of the budget;
  - put at least one top-priority action on the plan.
- **Expected actions:**
  - etcd on storage with guaranteed IOPS and an alert on etcd write-ahead-log fsync latency;
  - a burn-rate page for this SLI (a 2%-in-1-hour page would have fired within minutes, see L-005);
  - a runbook step to move or shed heavy writers, such as noisy controllers (see L-036).
- **Check the attribution.** If a tenant's controller caused the write storm, the platform still owns the budget burn, because protecting the shared control plane is the platform's job. The tenant gets an action too.

</details>

**References**

- Official: [Kubernetes scalability SLIs and SLOs (SIG Scalability)](https://github.com/kubernetes/community/blob/main/sig-scalability/slos/slos.md) — Reading goal: read the definitions and thresholds for API call latency and Pod startup latency.
- Official: [Google SRE workbook: example error budget policy](https://sre.google/workbook/error-budget-policy/) — Reading goal: see how a policy states what happens when the budget is spent.
- Official: [Kubernetes metrics reference](https://kubernetes.io/docs/reference/instrumentation/metrics/) — Reading goal: find `apiserver_request_duration_seconds` and its labels.
- Study: [Google SRE workbook: alerting on SLOs](https://sre.google/workbook/alerting-on-slos/) — Reading goal: choose burn-rate windows and thresholds for paging and tickets.

**Related:** [L-057 burn-rate alerts, tested](L-057-slo-error-budget-burn-rate-alerting.md) · [L-005 finance data freshness SLO](L-005-finance-data-freshness-slo.md) · [L-036 API server overload](L-036-kubernetes-api-server-overload-from-controller.md) · [L-035 upgrade programme](L-035-kubernetes-upgrade-programme-deprecated-apis.md) · [S-034 PDB blocks node drain](../03-senior/S-034-kubernetes-pdb-blocks-node-drain.md)
