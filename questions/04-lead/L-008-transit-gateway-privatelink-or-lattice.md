# L-008 · Transit Gateway, PrivateLink or VPC Lattice: how should sixty VPCs talk to each other?

> “We have about sixty VPCs across twenty-five accounts, an on-premises data centre, and two acquired companies whose IP ranges overlap with ours. Teams want to call each other's services, and security wants every service-to-service call authorised. Which connectivity model do you standardise on, and why?”

**ID:** L-008 · **Band:** Lead · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Networking, Security, Architecture, Cost · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You separate two problems: **network connectivity** (routing between address spaces, on-premises links, inspection) and **service connectivity** (one application calling another, with authorisation).
- You know what each AWS option is for:
  - **Transit Gateway** is a routing hub. It can't route between identical or overlapping ranges.
  - **PrivateLink** publishes one service privately. Ranges may overlap.
  - **VPC Lattice** is an application-layer service network, with IAM-style auth policies.
- You consider **operating model and cost structure**: who owns what, how teams self-serve, and how each option charges (attachments, endpoints, services, data processed, requests).
- You recommend a **combination** with clear rules for which to use when, and a migration path.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd split it into two layers, because no single option solves both well.

For network connectivity, I'd keep a Transit Gateway in a network account. It connects VPCs and the data centre, and it's where central egress and inspection live. But it routes IP ranges, so it can't connect VPCs whose ranges overlap, and it doesn't authorise individual calls. Anything on it can reach anything its route tables and security groups allow.

For service-to-service calls, I'd standardise on VPC Lattice. Teams register services in a service network shared through Resource Access Manager. Consumers' VPCs associate with it, and auth policies, which are IAM policy documents, decide which principals can call which service. That gives security per-call authorisation, and it works across accounts. Lattice also handles the address translation, so the acquired companies' overlapping ranges stop being a blocker for service calls.

PrivateLink stays for specific cases: exposing one service to a third party or a customer, consuming SaaS, or where a team needs a plain TCP endpoint through a Network Load Balancer.

The rule for teams is simple. A new service-to-service call goes through Lattice. Anything that needs routing, on-premises access or inspection goes through Transit Gateway. External sharing goes through PrivateLink. Then I'd model costs from real traffic, because all three charge for data processed and they add up differently.”

</details>

## How it works and why

**Transit Gateway: a regional routing hub.** It interconnects VPCs and on-premises networks through attachments (VPC, Direct Connect gateway, VPN, peering with other transit gateways, and others), with route tables to segment traffic. Its strengths are scale, on-premises integration and centralised inspection. Its limits for this question are:
- AWS documents that it **doesn't support routing between VPCs with identical or overlapping CIDRs**;
- it works at the network layer, so authorising individual service calls is left to security groups, network ACLs and the application.

**PrivateLink: publish one service.** A provider puts a Network Load Balancer in front of the service and creates an endpoint service. Consumers create an interface endpoint in their VPC, which appears as local IP addresses. Traffic is one-directional (consumer to provider), and AWS's multi-VPC whitepaper notes that **consumer and provider VPCs can have overlapping ranges**. It is excellent for exposing a few services, including to other organisations. At large scale it can be operationally heavy: one endpoint per consumer VPC per service.

**VPC Lattice: an application networking layer.** Lattice connects **services** (HTTP, HTTPS, gRPC or TLS listeners with targets such as instances, IP addresses, Lambda functions, ALBs, ECS tasks and Kubernetes Pods) and **resource configurations** (for example a database endpoint) through a **service network**. Key points:
- A VPC associated with a service network can reach the services in it. A VPC can have only one association; to reach more service networks, use service-network VPC endpoints.
- **Auth policies** are IAM policy documents attached to the service network or a service. For a call to succeed, both the auth policy and the caller's identity-based policy must allow it. This gives per-call authorisation using the caller's IAM identity.
- The Lattice FAQ says it can perform network address translation for services across VPCs and accounts, including between overlapping IPv4 and IPv6 address spaces.

**Cost structure.** All three have different pricing dimensions, which matter more than list prices:
- **Transit Gateway:** an hourly charge per attachment plus a charge per GB processed;
- **PrivateLink interface endpoints:** an hourly charge per endpoint per zone plus per GB processed;
- **VPC Lattice:** an hourly charge per service, per GB processed and per request above a free tier. Its pricing page says inter-zone data is included in the processing charge.

Model each option with your own traffic matrix.

The diagram shows the recommended combination. Blue is the network layer, green is the service layer, purple is external sharing.

```mermaid
flowchart TB
  subgraph NetAcct["Network account"]
    TGW["Transit Gateway<br/>route tables per environment"]
    INSP["Inspection VPC<br/>central egress and firewall"]
  end
  DC["On-premises data centre"] -->|"Direct Connect gateway attachment"| TGW
  TGW -->|"Egress and east-west inspection"| INSP
  subgraph SvcNet["Lattice service network, shared via RAM"]
    S1["orders service"]
    S2["payments service"]
  end
  VA["Team A VPC<br/>10.1.0.0/16"] -->|"VPC attachment"| TGW
  VA -->|"Service network association"| SvcNet
  VB["Acquired company VPC<br/>10.1.0.0/16, overlaps"] -->|"Service network association"| SvcNet
  SvcNet -->|"Auth policy: allow only checkout role"| S2
  PROV["Partner account"] -->|"Interface endpoint"| PL["PrivateLink endpoint service<br/>public API for partners"]
  classDef net fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef svc fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ext fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef vpc fill:#f1f5f9,stroke:#475569,color:#0f172a
  class TGW,INSP,DC net
  class S1,S2 svc
  class PROV,PL ext
  class VA,VB vpc
```

The acquired company's VPC isn't attached to the Transit Gateway, because its range overlaps. It reaches shared services through Lattice instead.

## Worked example

**Decision rules for teams** (published in the platform handbook):

| Need | Use | Why |
| --- | --- | --- |
| Call another team's HTTP or gRPC service | VPC Lattice | Per-call IAM authorisation; no routing changes; works with overlapping ranges |
| Reach a database owned by another team | Lattice resource configuration, or PrivateLink | Expose only the endpoint, not the network |
| Reach on-premises systems | Transit Gateway | Routing and Direct Connect |
| Expose an API to a partner or customer | PrivateLink endpoint service | Designed for cross-organisation sharing |
| Egress to the internet, inspected | Transit Gateway to the inspection VPC | Central control |

**Auth policy** that lets only the checkout role call the payments service (account IDs and ARNs are placeholders):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "AWS": "arn:aws:iam::123456789012:role/checkout-service" },
      "Action": "vpc-lattice-svcs:Invoke",
      "Resource": "*",
      "Condition": { "StringEquals": { "vpc-lattice-svcs:RequestMethod": ["POST"] } }
    }
  ]
}
```

Callers must sign requests with AWS Signature Version 4 for IAM authorisation to identify them.

**Cost model shape** (rates **hypothetical**; use your Region's prices and your own traffic):

| Option for 40 service-to-service paths, 50 TB a month | Fixed monthly | Data-processing monthly | Notes |
| --- | --- | --- | --- |
| Transit Gateway only | 60 attachments × USD 36 = USD 2,160 | 50,000 GB × USD 0.02 = USD 1,000 | No per-call authorisation; overlapping ranges excluded |
| PrivateLink per path | 40 paths × 3 consumer VPCs × 3 zones × USD 7 = USD 2,520 | 50,000 GB × USD 0.01 = USD 500 | Many endpoints to manage |
| VPC Lattice | 40 services × USD 18 = USD 720 | 50,000 GB × USD 0.025 = USD 1,250, plus requests above free tier | Auth built in; request charge depends on call volume |

The point is not which is cheapest in this made-up table. The cost drivers differ: attachments and endpoints are fixed counts, while Lattice adds per-request charges. A chatty service with millions of small requests per hour changes the answer.

## What changes if…

**Follow-up:** “One service makes 50,000 small requests per second to another. Is Lattice still the right choice for that pair?”

<details>
<summary>Worked answer</summary>

Maybe not. At that rate the per-request charge, even after the free tier, can dominate, and an extra hop adds latency to every call. Options: keep the two services in the same VPC or the same account and connect them directly, use PrivateLink or a plain internal load balancer for that one pair, or batch calls so there are fewer, larger requests. Keep authorisation through mTLS or the application's own tokens if Lattice's IAM authorisation is removed. The standard is a default, not a law: document the exception, its reason and its cost, and review it when traffic changes.

**Common mistake:** choosing one technology for everything. Teams then force on-premises routing through a service-layer product, or force per-call authorisation onto a routing hub that can't express it.

</details>

## Practice and references

**Exercise:** Draw your own (or an imagined) estate: list VPCs, their ranges, on-premises links and five important service-to-service calls. For each call, pick Transit Gateway, PrivateLink or Lattice using the decision rules, and note any overlap that forces a choice.

<details>
<summary>Answer key</summary>

A good answer marks every VPC with overlapping ranges and shows that those VPCs can't use Transit Gateway routing to each other. It routes on-premises access and inspected egress through Transit Gateway, puts internal service calls through Lattice with an auth policy per sensitive service, and uses PrivateLink for anything external. It also names who owns the service network (platform team) and how a team requests access (pull request against the auth policy), because the operating model matters as much as the technology.

</details>

**References**

- Official: [What is Amazon VPC Lattice?](https://docs.aws.amazon.com/vpc-lattice/latest/ug/what-is-vpc-lattice.html) — Reading goal: learn services, target groups, listeners, service networks and resource configurations.
- Official: [Control access to VPC Lattice services using auth policies](https://docs.aws.amazon.com/vpc-lattice/latest/ug/auth-policies.html) — Reading goal: understand how auth policies combine with identity-based policies.
- Official: [What is AWS Transit Gateway?](https://docs.aws.amazon.com/vpc/latest/tgw/what-is-transit-gateway.html) — Reading goal: list the attachment types and how route tables segment traffic.
- Official: [Amazon VPC attachments in AWS Transit Gateway](https://docs.aws.amazon.com/vpc/latest/tgw/tgw-vpc-attachments.html) — Reading goal: confirm the restriction on identical and overlapping CIDRs.
- Official: [What is AWS PrivateLink?](https://docs.aws.amazon.com/vpc/latest/privatelink/what-is-privatelink.html) — Reading goal: see the endpoint types and when to use each.
- Study: [Building a scalable and secure multi-VPC network — AWS PrivateLink](https://docs.aws.amazon.com/whitepapers/latest/building-scalable-secure-multi-vpc-network-infrastructure/aws-privatelink.html) — Reading goal: compare PrivateLink with routing-based designs, including overlapping ranges.

**Related:** [L-002 single account to multi-account](L-002-single-account-to-multi-account.md) · [P-004 NAT gateway versus VPC endpoints](../02-practitioner/P-004-nat-gateway-versus-vpc-endpoints.md) · [S-006 cross-zone data transfer cost](../03-senior/S-006-cross-zone-data-transfer-cost.md)
