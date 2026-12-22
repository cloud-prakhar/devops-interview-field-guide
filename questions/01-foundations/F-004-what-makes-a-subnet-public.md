# F-004 · What makes an AWS subnet public?

> “Two EC2 instances sit in the same VPC. One can download updates from the internet and one can’t. Explain what decides that, and what actually makes a subnet ‘public’.”

**ID:** F-004 · **Band:** Foundations · **Technology:** AWS · **Style:** Concept · **Roles:** Cloud Platform, DevOps · **Domains:** Networking, Architecture · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- “Public” is a property of the subnet's **route table**: a route to an internet gateway. It is not a checkbox or a name tag.
- An instance in a public subnet also needs a **public IPv4 address** (or Elastic IP) to talk to the internet directly. Private instances reach out through a **NAT gateway**, which allows outbound connections only.
- You can name the other layers that still have to allow the traffic (security groups, network ACLs) and how you'd check each one.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A Virtual Private Cloud (VPC) is my private network in AWS, and every subnet is associated with one route table. A subnet is public when that route table has a default route, `0.0.0.0/0`, pointing at an internet gateway. That's literally the definition AWS uses.

But the route alone isn't enough. The instance also needs a public IP address or an Elastic IP, because the internet gateway translates between that public address and the private one.

A private subnet has no route to the internet gateway. If instances there need updates, the default route points at a NAT gateway that sits in a public subnet. The NAT lets them start outbound connections but doesn't let the internet start connections to them.

So for the instance that can't download updates, I'd check in order: its subnet's route table, whether it has a public IP or a NAT route, then the security group's outbound rules and the network ACL.”

</details>

## How it works and why

**Route tables decide where packets go.** Each subnet is associated with exactly one route table (explicitly, or the VPC's main table by default). Every route table has a `local` route for the VPC's own address range, so all subnets in a VPC can reach each other unless security controls block them. AWS chooses the **most specific matching route** (longest prefix match). So a `10.0.0.0/16 → local` route wins over `0.0.0.0/0 → igw-…` for internal traffic.

**AWS defines subnet types by routing:**

| Subnet type | Default route (`0.0.0.0/0`) | Can start internet connections? | Can be reached from internet? |
| --- | --- | --- | --- |
| Public | Internet gateway (IGW) | Yes, if the instance has a public IPv4 or Elastic IP | Yes, if security groups and network ACLs allow it |
| Private | NAT gateway (or none) | Through NAT only | No |
| Isolated (VPN-only or none) | None / virtual private gateway | No | No |

**What the internet gateway does.** It is a horizontally scaled, highly available VPC component. For IPv4 it performs one-to-one address translation between an instance's private IP and its public IP. An instance with no public IP has nothing to translate to, so even in a public subnet its internet traffic goes nowhere. This is the second most common cause of “can't reach the internet”.

**What a NAT gateway does.** It sits in a public subnet with an Elastic IP. Private instances send internet-bound traffic to it, and it rewrites the source to its own address. Responses come back to it and are forwarded to the instance. Connections started from the internet have nothing to match and are dropped. A standard NAT gateway lives in one Availability Zone (AZ), and AWS now also offers regional NAT gateways that span AZs. NAT gateways charge per hour and per gigabyte processed, so heavy traffic to AWS services such as S3 is often routed through VPC endpoints instead.

**The other layers still apply.** Routing says *where* a packet may go. Security groups (stateful, on the network interface) and network ACLs (stateless, on the subnet) say whether it is *allowed*. The default security group allows all outbound traffic, and the default network ACL allows everything in and out. Custom ones may not.

Read the diagram left to right. The green path is the public instance going straight out through the internet gateway. The amber path is the private instance going out through a NAT gateway. The red dotted arrow is the inbound connection that NAT does not allow.

```mermaid
flowchart LR
  subgraph Public["Public subnet: 0.0.0.0/0 → igw"]
    Pub["Instance with public IP"]
    NAT["NAT gateway<br/>with Elastic IP"]
  end
  subgraph Private["Private subnet: 0.0.0.0/0 → nat"]
    Priv["Instance, private IP only"]
  end
  Pub -->|"Outbound and inbound"| IGW["Internet gateway"]
  Priv -->|"Outbound only"| NAT
  NAT -->|"Translated to Elastic IP"| IGW
  IGW -->|"To and from"| Net["Internet"]
  Net -.-x|"New inbound connection: no route"| Priv
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef nat fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#172554
  class Pub good
  class NAT,Priv nat
  class IGW,Net edge
  linkStyle 4 stroke:#dc2626,color:#7f1d1d
```

## Worked example

**Read-only diagnosis with the AWS CLI v2.** Instance and subnet IDs are placeholders, and the output is illustrative.

```bash
# Which subnet is the instance in, and does it have a public IP?
aws ec2 describe-instances --instance-ids i-0abc123example \
  --query 'Reservations[0].Instances[0].{subnet:SubnetId,publicIp:PublicIpAddress,privateIp:PrivateIpAddress}'
# {"subnet": "subnet-0priv111", "publicIp": null, "privateIp": "10.0.12.34"}

# Which route table is associated with that subnet?
aws ec2 describe-route-tables --filters Name=association.subnet-id,Values=subnet-0priv111 \
  --query 'RouteTables[0].Routes[].[DestinationCidrBlock,GatewayId,NatGatewayId]' --output text
# 10.0.0.0/16   local   None
#                                          <- no 0.0.0.0/0 route at all: no internet path
```

If the query returns nothing, the subnet uses the VPC's **main** route table. Query that with `Name=association.main,Values=true` and `Name=vpc-id,Values=<vpc-id>`.

**Interpretation:** no public IP and no default route, so this instance cannot reach the internet. The fix depends on intent. A private application server should get a `0.0.0.0/0 → nat-…` route (or VPC endpoints for AWS services only). It should not be moved to a public subnet.

**Verify after the change:** on the instance, `curl -sS -o /dev/null -w '%{http_code}\n' https://aws.amazon.com` returns `200`, and `curl -s https://checkip.amazonaws.com` prints the NAT gateway's Elastic IP rather than the instance's own address.

## What changes if…

**Follow-up:** “Someone ‘fixes’ the private instance by giving it a public IP. Does it work now?”

<details>
<summary>Worked answer</summary>

No. The public IP is only useful if the subnet's route table sends `0.0.0.0/0` to an internet gateway. The private subnet's default route still points at the NAT gateway, or nowhere, so outbound traffic either goes through NAT or is dropped. Responses addressed to the public IP never line up with the path the traffic took. The instance's reachability doesn't improve, but the public IP now exists. If someone later changes the route table, the instance becomes directly exposed.

**Common mistake:** treating “public” as an instance setting or a subnet name. Subnets named `private-a` with an IGW route are public, and teams have exposed databases this way. Always check the route table and the instance's public IP, not the name. The correct fix for a private server is a NAT route or VPC endpoints.

</details>

## Practice and references

**Exercise:** On paper, design a VPC `10.0.0.0/16` with one public and one private subnet in each of two AZs. Write each route table, including the `local` route, and say which subnet hosts the NAT gateway(s).

<details>
<summary>Answer key</summary>

Public route table (shared by both public subnets): `10.0.0.0/16 → local`, `0.0.0.0/0 → igw-…`. Private route table per AZ: `10.0.0.0/16 → local`, `0.0.0.0/0 → nat-<same AZ>`, with each zonal NAT gateway in the public subnet of its AZ. A single regional NAT gateway is the alternative. Using one per AZ means losing one AZ doesn't cut the other AZ's outbound access. Using one zonal NAT for both AZs saves money but creates a cross-AZ dependency and cross-AZ data charges.

</details>

**References**

- Official: [Subnets for your VPC](https://docs.aws.amazon.com/vpc/latest/userguide/configure-subnets.html) — Reading goal: read the subnet-type definitions based on routing.
- Official: [How route priority works](https://docs.aws.amazon.com/vpc/latest/userguide/route-tables-priority.html) — Reading goal: understand longest prefix match with an example route table.
- Study: [NAT gateways](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-nat-gateway.html) — Reading goal: compare public versus private NAT and note the pricing and troubleshooting sections.

**Related:** [P-001 three-tier request path](../02-practitioner/P-001-three-tier-orders-on-aws.md)
