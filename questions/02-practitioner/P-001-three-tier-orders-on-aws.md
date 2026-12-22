# P-001 · Trace an order through a three-tier AWS design

> “Draw a three-tier web application on AWS. As I submit an order, where does my request go, and which components can actually reach the database?”

**ID:** P-001 · **Band:** Practitioner · **Technology:** AWS · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Networking, Security, Databases · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You name the **three tiers by responsibility** (presentation, application/business logic, data), not by AWS product. You explain why a load balancer is a traffic component, not the presentation tier.
- You draw **subnets per tier across at least two Availability Zones (AZs)** and trace the order request hop by hop, including the internal hop from web to application.
- You answer “who can reach the database” with **evidence**: security-group rules that reference other security groups, private subnets with no internet route, and a database that is not publicly accessible. “It's in a private subnet” alone isn't enough.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd draw one VPC across two Availability Zones, with three layers of subnets in each zone.

Public subnets hold only the internet-facing Application Load Balancer (ALB) and NAT gateways. Private application subnets hold the web tier and the order service. Private data subnets hold Amazon RDS for PostgreSQL in a Multi-AZ deployment.

When you press *Place order*, your browser resolves our domain through Route 53. It connects over HTTPS to the public ALB, which ends TLS and forwards to a healthy web-tier instance in either zone. The web tier is the **presentation tier**. It renders the page, validates the form and calls the order API. The ALB isn't presentation. It just chooses a healthy target and forwards the request; it never builds a page or holds UI state.

The web tier calls an internal ALB in front of the **application tier**. The order service there checks stock, prices the order and writes it in one database transaction to the RDS primary endpoint.

Only the order service can reach the database. The database security group allows PostgreSQL port 5432 *only* from the application tier's security group. The web tier, the ALBs and the internet have no rule. The data subnets also have no route to an internet gateway, and the instance isn't publicly accessible. Operators get in through Systems Manager Session Manager, not an open SSH port.”

</details>

## How it works and why

**Workload and assumptions.** A retail site takes around 50 orders per second at peak. Each order is a few small writes that must be atomic. Availability target is high but single-region. Assume an EC2- or container-based web tier, a separate order service, and PostgreSQL on Amazon RDS. A payment provider is called over the internet.

**Tiers are responsibilities, not boxes.**

| Tier | Responsibility | Example components | Must not |
| --- | --- | --- | --- |
| Presentation | Render UI, input validation, session handling, call APIs | Web servers or a single-page app served from S3 + CloudFront | Hold the system of record, or reach the database |
| Application (business logic) | Pricing, stock reservation, order rules, transactions | Order service behind an internal ALB | Be reachable from the internet directly |
| Data | Durable state, integrity, backup | RDS PostgreSQL Multi-AZ | Be publicly accessible |

The ALB sits *in front of* a tier. It terminates TLS, applies listener rules (host or path routing), runs health checks and spreads requests. It does not generate HTML, validate forms or keep user state. If you deleted the web tier and pointed the ALB straight at the order service, you would not have “moved presentation into the ALB”. You would have exposed your business API to the internet.

**Subnets and routes.** A subnet is “public” only because its route table sends `0.0.0.0/0` to an internet gateway. App and data subnets route `0.0.0.0/0` to a NAT gateway (app tier, for the payment call) or have no default route at all (data tier). Traditionally a NAT gateway lives in one AZ, so you deploy one per AZ to avoid a cross-zone dependency. AWS now also offers a *regional* NAT gateway that expands across AZs automatically. Either way, make the choice deliberately.

**Traffic permissions: security groups referencing security groups.** Security groups are stateful, so allowing the inbound request automatically allows its response. Instead of IP ranges, each tier's inbound rule names the *previous* tier's security group:

| Security group | Inbound rule | Source |
| --- | --- | --- |
| `sg-alb-public` | TCP 443 | `0.0.0.0/0` |
| `sg-web` | TCP 8080 | `sg-alb-public` |
| `sg-alb-internal` | TCP 443 | `sg-web` |
| `sg-app` | TCP 8443 | `sg-alb-internal` |
| `sg-db` | TCP 5432 | `sg-app` **only** |

That table *is* the answer to “who can reach the database”. Membership in `sg-app` is what grants access, so new app instances get access automatically and nothing else does. Network ACLs (stateless, subnet-level) can add a coarse second layer, but they need explicit return-traffic rules, so keep them simple.

**Availability boundaries.** Each tier spans two AZs. The ALBs only route to healthy targets. RDS Multi-AZ keeps a synchronous standby in another AZ. On failure, RDS flips the DNS record of the endpoint to the standby. AWS documents typical failover times of 60–120 seconds, and the application must reconnect. That is why connection pools need DNS re-resolution and retries.

**Failure paths.** Web instance dies: ALB health checks remove it and the Auto Scaling group replaces it. AZ lost: the ALBs keep using the other zone, which must have enough spare capacity. RDS fails over: writes fail for about a minute or two, and the order service should retry idempotently with an order ID so that a retry never creates two orders. Payment provider slow: the app tier needs timeouts and a circuit breaker, so threads don't pile up.

**Recovery objectives.** Example targets: recovery time objective (RTO) under 5 minutes for single-AZ failure, and recovery point objective (RPO) of zero for committed orders thanks to synchronous standby. Point-in-time restore covers human error, and you need to test restores.

**Observability.** ALB metrics (`HTTPCode_Target_5XX_Count`, `TargetResponseTime`, `UnHealthyHostCount`), app latency and error rate per endpoint, RDS `DatabaseConnections`, CPU and replica lag, plus access logs to trace one order across tiers with a request ID.

**Cost drivers.** Two ALBs (hourly charge plus capacity units), NAT gateways (hourly plus per-GB processed), RDS Multi-AZ (roughly double the single-instance compute, because the standby is billed), and cross-AZ data transfer between tiers. Check the current AWS pricing pages for your region before you quote numbers.

**Alternative.** For spiky, low-ops workloads: a static front end on S3 + CloudFront, API Gateway + Lambda for the order logic, and DynamoDB or Aurora Serverless for data. The tiers still exist, but you trade server management for per-request pricing and different limits (cold starts, concurrency).

### Topology

Read left to right. Blue boxes are the edge, green boxes are compute tiers and purple is the data tier. Arrow labels show the port each security group allows. The red dotted arrows are denied paths: no rule exists for them.

```mermaid
flowchart LR
  User["Customer browser"] -->|"HTTPS 443"| ALB["Public ALB<br/>public subnets, AZ a + b"]
  subgraph AppSubnets["Private app subnets, AZ a + b"]
    Web["Web tier: presentation<br/>sg-web"]
    IALB["Internal ALB<br/>sg-alb-internal"]
    App["Order service: business logic<br/>sg-app"]
  end
  subgraph DataSubnets["Private data subnets, AZ a + b, no internet route"]
    DB[("RDS PostgreSQL primary<br/>sg-db")]
    Standby[("Synchronous standby<br/>other AZ")]
  end
  ALB -->|"8080 from sg-alb-public"| Web
  Web -->|"443 from sg-web"| IALB
  IALB -->|"8443 from sg-alb-internal"| App
  App -->|"5432 from sg-app only"| DB
  DB -.->|"Synchronous replication"| Standby
  Web -.-x|"No rule: denied"| DB
  ALB -.-x|"No rule: denied"| DB
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef compute fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef data fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class User,ALB edge
  class Web,IALB,App compute
  class DB,Standby data
  linkStyle 6,7 stroke:#dc2626,color:#7f1d1d
```

### Request path for one order

Read top to bottom. The coloured boxes group each tier, so you can see the request cross each boundary once. Only the application box talks to the data box.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Edge
  participant B as Browser
  participant R as Route 53
  participant L as Public ALB
  end
  box rgb(220,252,231) Presentation tier
  participant W as Web tier
  end
  box rgb(254,243,199) Application tier
  participant I as Internal ALB
  participant O as Order service
  end
  box rgb(237,233,254) Data tier
  participant D as RDS primary
  end
  B->>R: Resolve shop.example
  R-->>B: ALB addresses
  B->>L: POST /checkout over HTTPS
  L->>W: Forward to a healthy target
  W->>W: Validate form, build API call
  W->>I: POST /orders with request ID
  I->>O: Forward to a healthy target
  O->>D: BEGIN, reserve stock, insert order, COMMIT
  D-->>O: Commit acknowledged
  O-->>W: 201 Created, order ID
  W-->>B: Confirmation page
```

## Worked example

**Prove “only the app tier can reach the database” with read-only checks.** These need AWS CLI v2 and permissions to describe EC2 and RDS. The IDs are placeholders and the output is illustrative.

```bash
# 1. Which sources may reach the DB port?
aws ec2 describe-security-groups --group-ids sg-db0123 \
  --query 'SecurityGroups[0].IpPermissions[].{port:FromPort,fromSG:UserIdGroupPairs[].GroupId,cidr:IpRanges[].CidrIp}'
# [{"port": 5432, "fromSG": ["sg-app0456"], "cidr": []}]     <- only sg-app, no CIDR ranges

# 2. Is the database publicly accessible, and in which subnets?
aws rds describe-db-instances --db-instance-identifier orders-db \
  --query 'DBInstances[0].{public:PubliclyAccessible,multiAZ:MultiAZ,subnets:DBSubnetGroup.Subnets[].SubnetIdentifier}'
# {"public": false, "multiAZ": true, "subnets": ["subnet-data-a", "subnet-data-b"]}

# 3. Do the data subnets have an internet route?
aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=subnet-data-a \
  --query 'RouteTables[0].Routes[].{dest:DestinationCidrBlock,target:GatewayId||NatGatewayId}'
# [{"dest": "10.20.0.0/16", "target": "local"}]          <- local only: no IGW, no NAT
```

**Optional reachability proof.** VPC Reachability Analyzer can evaluate a path, for example web instance to DB port 5432, and should report *not reachable* with the blocking component. Each analysis is charged, so check pricing before running it in a shared account.

**Success looks like:** one security-group source on 5432, `PubliclyAccessible: false`, `MultiAZ: true`, and data route tables with only the `local` route.

**What can go wrong:** a “temporary” rule allowing `10.0.0.0/8` on 5432. It quietly lets every subnet, including the web tier, reach the database. Search for CIDR-based rules on database ports in your audits.

## What changes if…

**Follow-up:** “A developer says: let's skip the web tier and have the React app call the order service directly through the public ALB. Is the three-tier design broken?”

<details>
<summary>Worked answer</summary>

Not necessarily. The presentation tier moves into the browser: static assets served from S3 behind CloudFront, running in the user's browser. The order API becomes internet-facing. So what was an internal boundary becomes a public one, and the API needs everything a public endpoint needs. That means authentication on every call, input validation on the server (never trust the browser's validation), rate limiting or AWS WAF rules, and CORS configured for your own origin only. The database rule doesn't change: still only `sg-app` on 5432. You drop the web servers and the internal ALB, which reduces cost and hops.

**Common mistake:** assuming the ALB now “does presentation” and moving business validation into the browser. Anyone can call the API directly with crafted requests, for example a negative quantity. Every business rule must still be enforced in the application tier.

</details>

## Practice and references

**Exercise:** Draw the security-group table for a variant where the order service also reads a Redis cache (ElastiCache, port 6379) and a reporting job on a separate EC2 instance needs read-only access to the database. Which rules do you add, and to which group?

<details>
<summary>Answer key</summary>

Add `sg-cache` with inbound 6379 from `sg-app` only. For reporting, create `sg-reporting` and add an inbound rule on `sg-db` for 5432 from `sg-reporting`. Then use a database role with read-only grants. Better still, point reporting at a read replica, so heavy queries can't slow order writes. Security groups control *network* reachability. Database privileges control *what* the connection can do. You need both.

</details>

**References**

- Official: [Security group rules (Amazon VPC)](https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html) — Reading goal: confirm when a rule can reference another security group and how such rules count.
- Official: [Multi-AZ DB instance deployments for Amazon RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZSingleStandby.html) — Reading goal: understand the synchronous standby and how failover changes the endpoint's DNS.
- Official: [Regional NAT gateways](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateways-regional.html) — Reading goal: compare zonal and regional NAT gateways for the app tier's outbound path.
- Study: [AWS Architecture Blog — Building a three-tier architecture on a budget](https://aws.amazon.com/blogs/architecture/building-a-three-tier-architecture-on-a-budget/) — Reading goal: map presentation, logic and data tiers onto a serverless variant and compare it with the EC2 design here.

**Related:** [S-001 detect and replace a hung web process](../03-senior/S-001-hung-process-health-checks.md)
