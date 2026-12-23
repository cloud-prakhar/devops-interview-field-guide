# L-048 · Designing a Google Cloud organisation with Shared VPC

> “We have about 30 product teams on Google Cloud. Each team created its own project and its own VPC; there are dozens of peerings, some address ranges overlap with each other and with the data centre, and nobody can say who's allowed to open a firewall rule. You're asked to design the target organisation and network. What do you build, and how do you get there?”

**ID:** L-048 · **Band:** Lead · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Networking, Security, Architecture · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Resource hierarchy as the control surface:** folders by environment (and business unit if needed), so organisation policies, IAM and hierarchical firewall policies are set once and inherited.
- **Shared VPC** to centralise the network:
  - **host projects** own the VPC networks, subnets, routes and firewalls;
  - teams' **service projects** attach to a host and deploy into the subnets they're allowed to use;
  - **billing stays with the service project** that owns the resource.
- **Separation of duties through roles:**
  - Shared VPC Admin (`compute.xpnAdmin`) at organisation or folder level;
  - Network Admin and Security Admin in host projects;
  - Network User (`compute.networkUser`) granted per subnet to service project admins.
- **Know the constraints:**
  - a service project attaches to **one** host project at a time, and a service project can't itself be a host;
  - VPC Network Peering is **not transitive**;
  - Network Connectivity Center (NCC) VPC spokes connect many VPCs through a hub.
- **One IP plan** that doesn't overlap with on-premises, including Pod and Service ranges for GKE.
- **A migration path**, not a big bang: new workloads go to Shared VPC first, then teams move per service.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The problem isn't really the peerings, it's that the network has no owner and no plan. I'd fix both.

**Organisation structure.** Under the organisation, a `platform` folder with the shared projects (network hosts, logging, security tools), and environment folders: `prod`, `nonprod` and `sandbox`, with team projects inside. Organisation policies and hierarchical firewall policies at the organisation and folder level: for example, deny inbound SSH from the internet everywhere, with lower levels unable to override it.

**Network.** One Shared VPC host project for production and one for non-production, each with a single global VPC and regional subnets. Interconnect or VPN to the data centre lands in the host projects. Each team's project becomes a service project. The platform team owns subnets, routes and firewall rules in the host projects, through the Network Admin and Security Admin roles. Teams get Network User on *their* subnets only, so they can create VMs, GKE clusters and serverless connectors there but can't change the network. Billing for each team's resources still lands in their own project, so chargeback is unaffected.

**Why not keep peering?** Peering isn't transitive, so a mesh of 30 VPCs needs pair-wise peerings that grow quadratically. Overlapping ranges can't be peered at all. If some workloads must keep separate VPCs, say an acquired company or a regulated enclave, I'd connect them as NCC VPC spokes on a hub, rather than peering.

**IP plan.** A single block for all of Google Cloud that doesn't overlap the data centre, split into environment blocks, then regions, then team subnets. I'd reserve space for GKE Pod and Service ranges.

**Migration.** New services go on Shared VPC from day one. Existing ones move per service: you can't move a running VM to a new network in place, so it's redeploy, cut over, then decommission the old VPC and its peerings. Teams whose ranges overlap move first, because they're the ones who can't be connected any other way.

**Guardrails** so it doesn't drift back: the organisation policy `compute.restrictSharedVpcHostProjects`, to control which host projects service projects can attach to, and `compute.skipDefaultNetworkCreation`, so new projects don't get a default network.”

</details>

## How it works and why

**Shared VPC.**
- Connects projects **within the same organisation**. A project is either a **host project** (contains one or more Shared VPC networks) or a **service project** (attached to a host).
- An organisation can have several host projects, but **each service project attaches to only one host**. A service project can't be a host to further service projects.
- **Billing** for a resource is attributed to the **service project** where it lives, even though it uses the host's network.
- An existing instance can't be reconfigured onto a Shared VPC network. New instances are created in the shared subnets.

**Administrative roles.**

| Role | Granted to | Can do |
| --- | --- | --- |
| Shared VPC Admin (`compute.xpnAdmin`) | Organisation or folder | Enable hosts, attach service projects, delegate |
| Network Admin | Host project | All network resources except firewall rules and SSL certificates |
| Security Admin | Host project | Firewall rules and SSL certificates |
| Network User (`compute.networkUser`) | Host project, or **specific subnets** | Use those subnets from service projects |

**Hierarchical firewall policies.** Attached to the organisation or folders. Rules can allow, deny or delegate (`goto_next`) to lower levels. Lower-level rules can't override a higher rule.

**Connecting VPCs.**
- **VPC Network Peering** doesn't provide transitive routing.
- **NCC VPC spokes** exchange subnet routes among all spokes on a hub, replacing pair-wise peering. A VPC spoke connects to one hub at a time.

The diagram shows the target layout.

```mermaid
flowchart TB
  ORG["Organisation<br/>org policies, hierarchical firewall"] --> PLAT["Folder: platform"]
  ORG --> PROD["Folder: prod"]
  ORG --> NP["Folder: nonprod"]
  PLAT --> HP["Host project: net-prod<br/>Shared VPC, subnets, firewall"]
  PLAT --> HN["Host project: net-nonprod"]
  PROD --> SP1["Service project:<br/>payments-prod"]
  PROD --> SP2["Service project:<br/>orders-prod"]
  SP1 -->|"Network User on<br/>payments subnet only"| HP
  SP2 -->|"Network User on<br/>orders subnet only"| HP
  HP -->|"Interconnect / HA VPN"| DC["Data centre<br/>10.0.0.0/10"]
  HP -->|"NCC VPC spoke"| HUB["NCC hub"]
  ENC["Regulated enclave VPC<br/>(separate)"] -->|"VPC spoke"| HUB
  classDef org fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef host fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef svc fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ext fill:#fef3c7,stroke:#b45309,color:#78350f
  class ORG,PLAT,PROD,NP org
  class HP,HN host
  class SP1,SP2 svc
  class DC,HUB,ENC ext
```

## Worked example

**The IP plan,** computed with Python's `ipaddress` module (real output). The data centre uses `10.0.0.0/10`, so Google Cloud gets `10.64.0.0/10`:

```text
environment blocks (one Shared VPC host project each):
  prod             10.64.0.0/12  (1,048,576 addresses)
  nonprod          10.80.0.0/12  (1,048,576 addresses)
  shared-services  10.96.0.0/12  (1,048,576 addresses)
  reserved         10.112.0.0/12  (1,048,576 addresses)
prod regions:
  europe-west2     10.64.0.0/14
  europe-west1     10.68.0.0/14
  us-east1         10.72.0.0/14
  spare            10.76.0.0/14
prod europe-west2 team subnets: 64 x /20 (4,096 addresses each)
  payments         10.64.0.0/20
  orders           10.64.16.0/20
  search           10.64.32.0/20
overlap with on-prem 10.0.0.0/10: False
```

Design notes:
- **Summarisable:** the data centre needs only one route to all of Google Cloud (`10.64.0.0/10`), and firewall rules can use environment blocks.
- **GKE:** Pod and Service secondary ranges are large. Plan them from the `reserved` block, per cluster, not from team subnets.
- **Headroom:** a spare region per environment and a whole reserved `/12`.

**Granting a team its subnet** (command from the gcloud reference; not run here, placeholders throughout):

```bash
gcloud compute networks subnets add-iam-policy-binding payments-ew2 \
  --project=net-prod --region=europe-west2 \
  --member=group:payments-admins@<your-org>.example \
  --role=roles/compute.networkUser
```

**Migration waves (illustrative):**

| Wave | Who | Why first | Exit check |
| --- | --- | --- | --- |
| 0 | Platform: host projects, Interconnect, hierarchical firewall, org policies | Foundation | Test service project reaches data centre |
| 1 | New services | No migration cost | All new deployments on Shared VPC |
| 2 | Teams with overlapping ranges | Can't be connected any other way | Old VPC and peerings deleted |
| 3 | Remaining teams, by dependency order | Remove peering mesh | Peering count → 0 (except NCC spokes) |

## What changes if…

**Follow-up:** “Two teams say Shared VPC makes them wait on the platform team for every firewall change. How do you keep central control without becoming a bottleneck?”

<details>
<summary>Answer</summary>

Centralise the rules that matter and delegate the rest safely:
- **Guardrails at the top:** organisation-level hierarchical firewall rules for what must never happen (inbound from the internet to admin ports, traffic between prod and nonprod). Lower levels can't override them.
- **Self-service in code:** firewall rules for team subnets live in a repository with a module per team. Teams open pull requests; CODEOWNERS routes approvals to the platform team only for rules that cross team boundaries. CI checks policy (no `0.0.0.0/0` ingress) automatically, and the pipeline applies with the Security Admin identity, not the team's.
- **Tag-based rules:** firewall rules that target secure tags or service accounts, so teams control which of *their* workloads get a rule without editing the rule itself.
- **Measure the wait:** track lead time for network changes as a platform service level objective.

**Common mistake:** granting teams Security Admin on the host project to “unblock” them. That gives every team control over every team's firewall.

</details>

## Practice and references

**Exercise:** A team wants its new project to use subnets from both `net-prod` and a separate `net-partner` host project that holds partner connectivity. What's the constraint, and what are two designs that work?

<details>
<summary>Answer key</summary>

- **Constraint:** a service project can attach to only one host project.
- **Designs that work:**
  - put partner connectivity into `net-prod` (or a dedicated partner subnet there), so the project only needs one host;
  - keep `net-partner` separate and connect it to `net-prod` through an NCC hub (both as VPC spokes) or through peering if the ranges allow, so workloads in `net-prod` subnets can reach partner ranges;
  - or split the workload into two service projects, one per host, if the parts are separable.
- **Check:** route exchange and firewall rules on both sides, and that ranges don't overlap.

</details>

**References**

- Official: [Shared VPC](https://cloud.google.com/vpc/docs/shared-vpc) — Reading goal: learn host and service projects, administrative roles, the one-host rule and billing.
- Official: [Hierarchical firewall policies](https://cloud.google.com/firewall/docs/firewall-policies) — Reading goal: set organisation-wide rules and delegate with `goto_next`.
- Official: [VPC Network Peering](https://cloud.google.com/vpc/docs/vpc-peering) — Reading goal: confirm peering isn't transitive and other limits.
- Official: [VPC spokes overview](https://cloud.google.com/network-connectivity/docs/network-connectivity-center/concepts/vpc-spokes-overview) — Reading goal: connect many VPCs through an NCC hub.
- Official: [Resource hierarchy](https://cloud.google.com/resource-manager/docs/cloud-platform-resource-hierarchy) — Reading goal: use folders for inheritance of policy and IAM.
- Official: [Secure tags for firewalls](https://cloud.google.com/firewall/docs/tags-firewalls-overview) — Reading goal: target firewall rules at tagged workloads.
- Study: [Python ipaddress module](https://docs.python.org/3/library/ipaddress.html) — Reading goal: build and check address plans in code.

**Related:** [L-043 Azure enterprise landing zone with ExpressRoute](L-043-azure-enterprise-landing-zone-expressroute.md) · [F-047 Google Cloud resource hierarchy and IAM roles](../01-foundations/F-047-google-cloud-resource-hierarchy-iam-roles.md) · [S-047 Organization policies and VPC Service Controls](../03-senior/S-047-google-cloud-vpc-service-controls-org-policy.md)
