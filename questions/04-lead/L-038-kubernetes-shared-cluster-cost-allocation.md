# L-038 · Who pays for the shared Kubernetes cluster? Choose a cost allocation model

> “Finance wants each product team to carry the cost of the shared Kubernetes clusters from next quarter. One team says it should be by actual CPU used; another says by what you reserve; the platform team asks who pays for the empty capacity and the system add-ons. You have to choose the model and defend it. What do you choose, and why?”

**ID:** L-038 · **Band:** Lead · **Technology:** Kubernetes · **Style:** Decision · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Cost, Architecture · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Know the three bases and their incentives:**
  - **Requests** (what the scheduler reserved) rewards right-sizing.
  - **Usage** (what was consumed) rewards over-requesting.
  - **max(request, usage)** charges for both reservation and bursting above it.
- **Idle and overhead are explicit lines, not hidden.** Empty capacity and shared system components are often the biggest numbers. Decide who owns them and what incentive that creates.
- **Know what common tools do.** GKE cost allocation uses requests. The OpenCost specification uses max(request, usage) for allocated resources such as CPU and GPU, and treats idle as a separate cost.
- **Prerequisites:** labels or namespaces that map to an owner, and requests on every workload. Without them there's nothing to allocate.
- **Roll it out carefully:** showback first, chargeback once teams trust the numbers, and a review loop that turns the data into right-sizing.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd split the cluster bill into three parts and decide each one separately.

Workload cost: I'd charge each team the greater of what it requested and what it used, per resource, over time. Requests are what the scheduler reserved for you, so nobody else could use that capacity, even if you sat idle. Charging by usage alone rewards teams that request a lot and use little, which is exactly what makes clusters expensive. Charging by requests alone lets a team that requests little but bursts far above it ride free on others' headroom. The OpenCost specification uses this max(request, usage) model for allocated resources such as CPU.

Idle cost, the capacity no workload reserved: by default the platform team owns it, with a utilisation target. Idle is mostly a result of how the platform sizes and scales nodes, so the people who can fix it should see it. If finance insists on full recovery, I'd spread it in proportion to each team's workload cost, but show it as a separate line so it stays visible.

Overhead (system namespaces, monitoring, ingress, control-plane fees): a platform charge spread in proportion to workload cost and published, so teams see what the platform costs.

Two prerequisites: every workload must have requests (we can enforce that at admission), and every namespace must map to a team and cost centre through labels.

I'd run it as showback for a quarter. Teams see their numbers and the right-sizing opportunities before money moves. Then chargeback.”

</details>

## How it works and why

**Why requests matter at all.** The scheduler places Pods using their resource *requests*. It makes sure that, for each resource type, the sum of requests on a node stays within its capacity, even when actual usage is low. A Pod that requests 500 millicores (half a CPU) takes that half-CPU out of what the scheduler can give anyone else, whether or not it uses it. Usage can go above the request, up to the limit if one is set.

**Three bases and what they reward.**

| Basis | Charged for | Rewards | Punishes | Seen in |
| --- | --- | --- | --- | --- |
| Requests | Reserved capacity | Accurate, low requests | Bursty workloads with low requests ride free | GKE cost allocation ("based on resource requests, not resources consumed") |
| Usage | Consumed capacity | Nothing useful: over-requesting is free | Efficient teams pay for others' empty reservations through idle | Simple metrics dashboards |
| max(request, usage) | The larger, per resource and time window | Right-sizing in both directions | Nothing unfair | OpenCost specification, for CPU, GPU and other allocation costs |

**Idle and overhead.** The OpenCost specification defines total cluster cost as workload costs plus cluster idle costs plus cluster overhead costs. Idle is the allocatable capacity that no workload reserved or used. On a well-run cluster it should be a modest buffer. On a badly sized one it's the largest line, and whoever owns it is the one with an incentive to fix it.

The diagram shows the split.

```mermaid
flowchart LR
  BILL["cluster bill:<br/>nodes, disks, control plane"] -->|"per resource, per hour"| ALLOC{"split"}
  ALLOC -->|"max(request, usage)<br/>per workload"| WL["workload cost<br/>by namespace / team label"]
  ALLOC -->|"capacity nobody<br/>reserved or used"| IDLE["idle cost"]
  ALLOC -->|"system namespaces,<br/>add-ons, control plane"| OH["overhead"]
  WL -->|"showback, then chargeback"| TEAM["team cost centres"]
  IDLE -->|"default: platform budget<br/>with utilisation target"| PLAT["platform team"]
  OH -->|"proportional platform charge,<br/>published"| TEAM
  IDLE -.->|"if full recovery required:<br/>proportional, separate line"| TEAM
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef wl fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef idle fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef oh fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  class BILL,ALLOC src
  class WL,TEAM wl
  class IDLE,PLAT idle
  class OH oh
```

**Prerequisites you can enforce.** Requests on every container and an owner label on every workload can both be enforced at admission. L-037 shows a ValidatingAdmissionPolicy that does exactly that. Without requests, a request-based model charges nothing and the scheduler packs blindly. Without owner labels, costs land in "unallocated".

## Worked example

**Lab measurement** (real run, 2026-12-23, single-node k3s v1.37.4, node of 16 vCPU). There are two tenants:
- **team-a:** 2 replicas of an idle web server, each requesting 500m CPU and 256Mi memory.
- **team-b:** 1 batch Pod requesting 100m CPU, with a 400m limit, running a busy loop.

`kubectl top` after about a minute:

```text
team-a  api-…-2ghf7   0m     12Mi
team-a  api-…-rgxnz   0m     12Mi
team-b  batch-…-wn6pt 386m   0Mi
node                  515m CPU in use; 1300m requested (8%) of 16 allocatable
```

**CPU allocation under each model** (hypothetical price: USD 25 per vCPU-month, so the node costs USD 400/month; CPU only, for clarity):

| Tenant | Requested | Used | By requests | By usage | By max(request, usage) |
| --- | --- | --- | --- | --- | --- |
| team-a | 1.0 vCPU | ~0 | USD 25.00 | USD 0.00 | USD 25.00 |
| team-b | 0.1 vCPU | 0.386 | USD 2.50 | USD 9.65 | USD 9.65 |
| kube-system (overhead) | 0.2 vCPU | ~0.129 | USD 5.00 | USD 3.23 | USD 5.00 |
| Idle | — | — | USD 367.50 | — | USD 360.35 |

What the table shows:
- **By usage**, team-a pays nothing for a full vCPU it took off the market.
- **By requests**, team-b pays for a tenth of what it burned.
- **max(request, usage)** charges each team for what it actually denied to others.
- **Idle dwarfs everything.** This lab node is mostly empty, which makes the real decision vivid: if idle is spread in proportion to allocated cost (USD 39.65 in total, including overhead), team-a's bill is about USD 25 + 25/39.65 × 360 ≈ USD 252 for an idle web server. Teams would rightly say that's the platform's sizing problem. That's why idle defaults to a platform budget with a utilisation target.

**Showback report a team might see** (illustrative, fictional numbers for a production cluster):

| Team | Workload cost | Share of overhead | Total | Right-sizing hint |
| --- | --- | --- | --- | --- |
| checkout | USD 4,120 | USD 412 | USD 4,532 | CPU requests 3× p95 usage on `cart-api`; suggest 40% lower |
| search | USD 6,880 | USD 688 | USD 7,568 | Bursts 2× above requests nightly; raise requests or schedule batch on spot pool |
| Platform idle (not charged) | — | — | USD 2,950 | Target: idle under 20% of allocatable |

## What changes if…

**Follow-up:** “A team runs GPU training jobs on a dedicated node pool that only they use, but it sits idle at night. Who pays for the idle GPUs?”

<details>
<summary>Answer</summary>

That team does. The general idle rule doesn't apply here, because the capacity exists only for them:
- **Dedicated capacity is charged in full to its owner**, including idle, because nobody else can use it. Taints and tolerations or node affinity that reserve a pool for one team also reserve its cost.
- **Help them reduce it.** Scale the pool to zero when no jobs are queued, use a shared GPU pool with fair scheduling instead, or use interruptible capacity for jobs that can checkpoint.
- **Make it visible.** Show GPU idle hours separately on their report, because a GPU-hour usually costs far more than a CPU-hour and the incentive needs to be strong.

**Common mistake:** applying one allocation rule to everything. Shared capacity, dedicated capacity and shared overhead need different rules, and the rules should be published before money moves, so teams can predict their bill.

</details>

## Practice and references

**Exercise:** A shared cluster has 64 allocatable vCPU at a hypothetical USD 20 per vCPU-month. Team X requests 16 vCPU and uses 4 on average. Team Y requests 4 and uses 10 on average. System namespaces request 4 and use 3. Calculate each team's CPU cost under max(request, usage), the idle cost, and team X's bill if idle were spread in proportion to workload cost. What would you advise each team?

<details>
<summary>Answer key</summary>

- **Workload cost:**
  - Team X: max(16, 4) = 16 vCPU, so USD 320.
  - Team Y: max(4, 10) = 10 vCPU, so USD 200.
  - System: max(4, 3) = 4 vCPU, so USD 80 (overhead).
- **Idle:** 64 − (16 + 10 + 4) = 34 vCPU, so USD 680.
- **If idle is spread in proportion to team workload cost** (X 320, Y 200, total 520), X gets 320/520 × 680 ≈ USD 418 of idle, for a total of about USD 738. The overhead share would come on top, if overhead is also spread.
- **Advice:**
  - Team X should lower requests towards its real peak, perhaps 6 vCPU after checking p95 usage, which saves about USD 200/month under max(request, usage).
  - Team Y should raise its requests towards its typical usage. Its cost barely changes, but its Pods stop relying on others' headroom and are less likely to be throttled or evicted under pressure.
  - The platform should look at why more than half the cluster is idle: node sizes, autoscaler settings, or headroom policy.

Averages simplify this. A real tool applies the formula per time window (for example hourly) and sums the results.

</details>

**References**

- Official: [Resource management for Pods and containers](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) — Reading goal: understand how requests drive scheduling and how limits cap usage.
- Official: [GKE cost allocation](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/cost-allocations) — Reading goal: see a provider's model based on requests, and how labels and namespaces appear in the billing export.
- Official: [AWS split cost allocation data](https://docs.aws.amazon.com/cur/latest/userguide/split-cost-allocation-data.html) — Reading goal: see how container-level costs and Kubernetes namespace tags appear in the cost and usage report.
- Study: [OpenCost specification](https://opencost.io/docs/specification/) — Reading goal: read the definitions of workload, idle and overhead costs and the max(request, usage) rule.

**Related:** [L-037 golden path with admission guardrails](L-037-kubernetes-internal-developer-platform-golden-path.md) · [L-034 one cluster or many](L-034-kubernetes-one-cluster-versus-many.md) · [F-038 requests, limits and OOMKilled](../01-foundations/F-038-kubernetes-requests-limits-oomkilled.md) · [L-032 cost anomaly detector](L-032-python-cost-anomaly-detector.md)
