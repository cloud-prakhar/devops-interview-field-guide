# L-043 · Enterprise Azure landing zone with ExpressRoute connectivity

> “A financial services company with two on-premises data centres is moving 200 applications to Azure over three years, across two UK regions. You're the platform lead. Lay out the landing zone and hybrid connectivity design, the decisions you'd make early because they're expensive to change, and how you'd organise the teams.”

**ID:** L-043 · **Band:** Lead · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Architecture, Networking, Reliability, Security · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Separate the expensive-to-change decisions** (IP address plan, network topology, management group structure, identity, DNS) from the ones you can evolve, and make the first set early and deliberately.
- **ExpressRoute resiliency is a choice:** Microsoft describes *standard* (one circuit, one peering location), *high* (ExpressRoute Metro: one circuit split across two sites in a metro) and *maximum* (two circuits at two different peering locations). For mission-critical workloads, Microsoft recommends maximum resiliency.
- **The rest of the path matters too:** zone-redundant gateways, a hub per region, routing that prefers ExpressRoute over a VPN backup (to avoid asymmetric routing), and failure-mode testing.
- **Topology choice:** Azure Virtual WAN (managed, for large-scale interconnectivity) or a traditional hub-and-spoke you build yourself; pick with reasons.
- **An operating model:** platform teams (connectivity, identity, management) as products; app teams onboard through subscription vending; clear ownership of changes to shared network.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd use the Azure landing zone reference as the skeleton and spend the early design time on the decisions that are hard to undo.

**IP addressing first.** Overlapping address space between on-premises and Azure is one of the most painful things to fix later, so I'd reserve a block for Azure that doesn't overlap on-premises, carve a block per region with room for more regions, and allocate spokes from it through the vending process. No team picks its own range.

**Topology.** Two regions, one hub per region. For a three-year, 200-application estate with mostly private connectivity, I'd consider Virtual WAN because Microsoft manages the hub routing, but if the security team needs a specific firewall design or fine-grained routing, a traditional hub-and-spoke is fine. Either way, it's one connectivity subscription per region in the Platform management group.

**ExpressRoute.** For a financial services firm, I'd design for maximum resiliency: two circuits at two different peering locations, ideally fed from the two data centres, each connected to the gateways in both regions, so losing one peering location, one data centre or one region still leaves a path. Gateways would be zone-redundant SKUs. A site-to-site VPN as a backup is possible for private peering, with ExpressRoute preferred through BGP local preference to avoid asymmetric routing.

**DNS and identity** I'd also settle early: a Private Resolver in each hub with conditional forwarding from on-premises, and a single set of `privatelink` zones.

**Operating model.** A connectivity team owns hubs, circuits and firewall rules as a product with a request API; app teams get subscriptions from vending with networking pre-wired. Changes to shared routing go through review and are tested in a non-production hub first.

And I'd prove the design with failure drills: shut one circuit's BGP session, fail a gateway zone, and watch traffic move, before the first critical app migrates.”

</details>

## How it works and why

**Decisions that are expensive to change.**

| Decision | Why it's hard to change later |
| --- | --- |
| IP address plan | Overlaps between on-premises and Azure block routing; renumbering live networks means downtime and rework |
| Network topology (Virtual WAN or hub-and-spoke) | Every spoke, route and firewall rule depends on it |
| Management group structure and policy | Moving subscriptions changes inherited policy and access |
| DNS design for private endpoints | Every private endpoint and on-premises resolver depends on it |
| Identity (tenant, admin model) | Everything authenticates through it |

**ExpressRoute resiliency models.**
- **Standard:** one circuit, two connections at a single peering location. The connections are active-active, but a failure of that site can cut connectivity.
- **High (ExpressRoute Metro):** one circuit split across two sites in the same metropolitan area, giving site diversity.
- **Maximum:** a pair of circuits across two distinct locations, removing single points of failure within the Microsoft network path. Microsoft recommends it for business- and mission-critical workloads.

**Gateways and backup paths.**
- ExpressRoute virtual network gateways come in availability-zone-enabled SKUs (ErGw1Az, ErGw2Az, ErGw3Az) and the scalable ErGwScale. Upgrades stay within a SKU family, so choosing the zone-enabled family up front avoids rebuilding.
- A site-to-site VPN can be a failover path for private peering. ExpressRoute is always primary; Microsoft advises setting a higher local preference for ExpressRoute routes on-premises to avoid asymmetric routing. There's no VPN failover for Microsoft peering.

**Topology.** The Cloud Adoption Framework compares Virtual WAN-based topologies (a Microsoft-managed service for large-scale interconnectivity) and traditional topologies.

The diagram shows the maximum-resiliency design.

```mermaid
flowchart LR
  DC1["Data centre 1"] -->|"circuit A"| PL1["Peering location 1"]
  DC2["Data centre 2"] -->|"circuit B"| PL2["Peering location 2"]
  PL1 -->|"connection"| GW1["Hub uksouth<br/>zone-redundant ER gateway"]
  PL1 -->|"connection"| GW2["Hub ukwest<br/>zone-redundant ER gateway"]
  PL2 -->|"connection"| GW1
  PL2 -->|"connection"| GW2
  GW1 --> SP1["Spokes uksouth<br/>(vended)"]
  GW2 --> SP2["Spokes ukwest<br/>(vended)"]
  classDef onp fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef edge fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef hub fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef spoke fill:#dcfce7,stroke:#15803d,color:#14532d
  class DC1,DC2 onp
  class PL1,PL2 edge
  class GW1,GW2 hub
  class SP1,SP2 spoke
```

## Worked example

**An IP plan that won't need renumbering.** On-premises uses `10.0.0.0/12` and `172.16.0.0/16` (hypothetical). I reserved `10.64.0.0/11` for Azure and computed the plan with Python's `ipaddress` module. Real output:

```text
uksouth  region 10.64.0.0/13  hub 10.64.0.0/20  spokes: 127 x /20, first 10.64.16.0/20, last 10.71.240.0/20
ukwest   region 10.72.0.0/13  hub 10.72.0.0/20  spokes: 127 x /20, first 10.72.16.0/20, last 10.79.240.0/20
spare region blocks: ['10.80.0.0/13', '10.88.0.0/13']
overlaps with on-premises: False
team default 10.8.0.0/16 overlaps on-premises: True
```

What the plan gives:
- **Each region gets a /13**, with a /20 hub and 127 spoke-sized /20 blocks, enough for 200 applications across two regions with room for growth.
- **Two spare /13 blocks** for future regions, without touching the existing plan.
- **The last line is why vending must allocate ranges:** a team that picks `10.8.0.0/16` "because it's the default in our template" collides with on-premises and can't be routed.

**Failure-mode analysis for connectivity** (design intent, to be proven by drills):

| Failure | Path that remains | How we prove it |
| --- | --- | --- |
| One connection of a circuit | The circuit's other connection (active-active) | Disable one BGP session in a test window |
| Peering location 1 | Circuit B through peering location 2 | Shut down circuit A's BGP sessions; check spoke reachability from both data centres |
| Data centre 1 | DC2 through circuit B to both hubs | DR exercise |
| One availability zone in uksouth | Zone-redundant gateway keeps serving | Review the gateway's zone configuration; rely on Microsoft's zone failure handling |
| Region uksouth | ukwest hub and its spokes, for applications deployed there | Application DR drill (see L-044) |

**Organising the platform** (illustrative):

| Team | Owns | Interface for app teams |
| --- | --- | --- |
| Connectivity | Hubs, circuits, firewalls, DNS resolvers, IP plan | Spoke request through vending; firewall rule requests as pull requests |
| Identity | Entra tenant configuration, privileged access | Groups and roles assigned by vending |
| Management | Logging, monitoring, policy | Diagnostic settings enforced by policy; dashboards |
| App teams | Their subscriptions and workloads | Golden-path templates |

## What changes if…

**Follow-up:** “Finance says two circuits at two peering locations, plus gateways in two regions, is too expensive for the first year, when only 10 non-critical apps will be in Azure. What do you do?”

<details>
<summary>Answer</summary>

Phase the connectivity, but don't phase the hard-to-change decisions:
- **Year one:** one circuit (standard or Metro resiliency, depending on what the provider offers), a zone-redundant gateway in the primary region, and a site-to-site VPN as backup for private peering. That fits 10 non-critical apps.
- **Keep the decisions that are expensive to reverse:** the full IP plan, the hub design, the gateway SKU family (zone-enabled) and DNS, so adding the second circuit later is additive, not a redesign.
- **Set a trigger:** the second circuit and the second region's gateway go live before the first critical application migrates. Write it in the migration plan with its cost, so it isn't a surprise.
- **Make the risk explicit:** document what a peering-location failure means in year one (fallback to VPN, with lower bandwidth) and get the business owner to accept it.

**Common mistake:** saving money by letting early teams choose their own address ranges and DNS, "to be fixed later". Later never comes cheaply: renumbering and re-plumbing DNS under live workloads costs far more than the circuits.

</details>

## Practice and references

**Exercise:** Two years in, the company acquires a business whose Azure tenant uses `10.64.0.0/16` for production. Describe your options for connecting the two estates and which you'd choose.

<details>
<summary>Answer key</summary>

- **The conflict:** the acquired range overlaps the uksouth region block (`10.64.0.0/13`), so direct peering or routing between them doesn't work.
- **Options:**
  1. renumber the acquired workloads into a spare block (`10.80.0.0/13`) — clean, but needs downtime and rework, best done as part of their migration into the landing zone;
  2. connect only specific services through Private Link (private endpoints in your spokes for their published services), which avoids routing their whole range;
  3. NAT at a boundary (for example, through network virtual appliances) — works, but adds complexity and breaks some protocols.
- **Choice:** Private Link for the few integrations needed now, and renumbering as part of moving their workloads into the landing zone. Avoid permanent NAT.

</details>

**References**

- Official: [Design for resiliency with ExpressRoute](https://learn.microsoft.com/en-us/azure/expressroute/design-architecture-for-resiliency) — Reading goal: compare standard, high and maximum resiliency.
- Official: [About ExpressRoute virtual network gateways](https://learn.microsoft.com/en-us/azure/expressroute/expressroute-about-virtual-network-gateways) — Reading goal: learn the gateway SKUs and the upgrade rules within a SKU family.
- Official: [Configure ExpressRoute and site-to-site VPN coexisting connections](https://learn.microsoft.com/en-us/azure/expressroute/expressroute-howto-coexist-resource-manager) — Reading goal: learn VPN as a failover path and how to avoid asymmetric routing.
- Official: [Define an Azure network topology](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/azure-best-practices/define-an-azure-network-topology) — Reading goal: compare Virtual WAN and traditional topologies.
- Official: [Plan for IP addressing](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/azure-best-practices/plan-for-ip-addressing) — Reading goal: see why overlapping address space is a major problem.
- Study: [Subscription vending implementation guidance](https://learn.microsoft.com/en-us/azure/architecture/landing-zones/subscription-vending) — Reading goal: see how vending allocates networks to new subscriptions.

**Related:** [S-043 Azure landing zone with policy guardrails](../03-senior/S-043-azure-landing-zone-policy-guardrails.md) · [P-043 Private endpoint DNS in hub-and-spoke](../02-practitioner/P-043-azure-private-endpoint-dns-hub-spoke.md) · [L-008 Transit Gateway, PrivateLink or Lattice](L-008-transit-gateway-privatelink-or-lattice.md)
