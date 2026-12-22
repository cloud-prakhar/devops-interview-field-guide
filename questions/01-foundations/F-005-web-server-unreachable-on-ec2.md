# F-005 · The new web server on EC2 times out

> “You launched an EC2 instance in a public subnet and started nginx on port 80. From your laptop, the browser just spins and times out. What do you check, and in what order?”

**ID:** F-005 · **Band:** Foundations · **Technology:** AWS · **Style:** Incident · **Roles:** Cloud Platform, SRE · **Domains:** Networking, Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You use the **symptom** to narrow the search. A *timeout* usually means packets are being dropped (security group, network ACL, routing). *Connection refused* means you reached the host but nothing is listening.
- You check layers in a sensible order and say **what evidence** would confirm or rule out each one.
- You know security groups are **stateful** and network ACLs are **stateless**, so a network ACL also needs an outbound rule for the response on ephemeral ports.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A timeout tells me packets are probably being silently dropped somewhere, so I'd work from the outside in.

First, does the instance have a public IP, and am I using that IP? Second, does the subnet's route table send `0.0.0.0/0` to an internet gateway? Third, does the security group allow inbound TCP 80 from my IP or from anywhere? Fourth, if the subnet uses a custom network ACL, does it allow inbound 80 *and* outbound traffic to the ephemeral ports? A network ACL is stateless, so the response needs its own rule.

Then I'd check the instance itself. Over Session Manager I'd run `curl localhost` and `ss -ltn` to confirm nginx is listening on `0.0.0.0:80`, not just `127.0.0.1`, and that no host firewall is dropping it.

If I'm still stuck, VPC Reachability Analyzer or VPC Flow Logs tell me which component rejects the traffic. If the browser had said ‘connection refused’ instead, I'd go straight to nginx.”

</details>

## How it works and why

**Timeout versus refused.** When a TCP connection attempt reaches a host where nothing listens on the port, the host's kernel replies with a reset, and your client reports *connection refused* almost instantly. When something in the path silently drops the packet, your client keeps retrying the handshake until it gives up: a *timeout*. Security groups and network ACLs drop silently. This one observation halves the search space.

**The path a request takes, and the controls on it:**

1. **Public IP.** The internet gateway (IGW) translates between the instance's public and private IPv4 addresses. No public IP or Elastic IP means no path.
2. **Route table.** The subnet must route `0.0.0.0/0` to an IGW, and the *return* traffic follows the same table.
3. **Network ACL (subnet level).** Stateless. Rules are evaluated in order from the lowest number, and the first match wins. Inbound needs `TCP 80 from 0.0.0.0/0`. Outbound needs to allow responses to the client's **ephemeral port**. AWS notes that the client chooses that range: many Linux clients use 32768–61000, and modern Windows uses 49152–65535. A common rule is outbound `TCP 1024-65535`. The default network ACL allows all traffic. Custom ones deny everything until you add rules.
4. **Security group (network interface level).** Stateful. If inbound 80 is allowed, the response is allowed automatically. New security groups have **no inbound rules** and allow all outbound.
5. **Host.** The OS firewall (`iptables`/`nftables`, `firewalld`), and the process must listen on the right address and port.

**Evidence for each hypothesis:**

| Hypothesis | Confirm or rule out with | Typical finding |
| --- | --- | --- |
| Wrong address or no public IP | `describe-instances` → `PublicIpAddress` | `null`, or you used the private IP |
| No IGW route | Route table for the subnet | `0.0.0.0/0` missing or pointing at NAT |
| Security group | Inbound rules on the instance's security groups | Only `22` allowed, or `80` allowed from a wrong CIDR |
| Network ACL | Custom ACL rules, both directions | Outbound ephemeral range missing |
| Not listening | `ss -ltnp` on the instance | nginx bound to `127.0.0.1:80`, or not running |
| Host firewall | `sudo nft list ruleset` or `iptables -L` | DROP rule on 80 |

**Tools that point at the culprit.** VPC Reachability Analyzer models the path between two endpoints and names the blocking component. Each analysis is charged. VPC Flow Logs record `ACCEPT` or `REJECT` for traffic at the network interface. A `REJECT` inbound on port 80 points at the security group or network ACL. An inbound `ACCEPT` with an outbound `REJECT` is the classic stateless network ACL signature.

Read the diagram from left to right: it is the order of the checks. Amber diamonds are questions and red boxes are the fixes. Each “No” branch is one of the common causes.

```mermaid
flowchart LR
  Sym{"Timeout or<br/>refused?"} -->|Refused| Host["Check nginx: ss -ltnp,<br/>bind address, service status"]
  Sym -->|Timeout| IP{"Public IP<br/>in use?"}
  IP -->|No| FixIP["Use public IP or<br/>attach Elastic IP"]
  IP -->|Yes| RT{"0.0.0.0/0 → igw?"}
  RT -->|No| FixRT["Fix subnet route table"]
  RT -->|Yes| SG{"Security group<br/>allows TCP 80?"}
  SG -->|No| FixSG["Add inbound 80 rule"]
  SG -->|Yes| ACL{"Network ACL allows 80 in<br/>and ephemeral ports out?"}
  ACL -->|No| FixACL["Add both ACL rules"]
  ACL -->|Yes| Host
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef fix fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef host fill:#dbeafe,stroke:#2563eb,color:#172554
  class Sym,IP,RT,SG,ACL q
  class FixIP,FixRT,FixSG,FixACL fix
  class Host host
```

## Worked example

**Prerequisites:** AWS CLI v2 with read access, and Session Manager access to the instance. IDs are placeholders, and the output is illustrative.

```bash
# 1. Security group inbound rules
aws ec2 describe-security-groups --group-ids sg-0web123 \
  --query 'SecurityGroups[0].IpPermissions[].[IpProtocol,FromPort,ToPort,IpRanges[].CidrIp]' --output text
# tcp 22 22
# 203.0.113.10/32                     <- only SSH from one address: port 80 is not allowed

# 2. Network ACL for the subnet (custom ACLs need both directions)
aws ec2 describe-network-acls --filters Name=association.subnet-id,Values=subnet-0pub111 \
  --query 'NetworkAcls[0].Entries[].[Egress,RuleNumber,Protocol,PortRange.From,PortRange.To,RuleAction]' --output text
# False 100 6 80 80 allow             <- inbound 80 allowed
# True  100 6 443 443 allow           <- outbound only 443: responses to ephemeral ports are DENIED
# ...   32767 -1 None None deny       <- the implicit "*" deny rule
```

Two problems are found: the security group lacks port 80, and the network ACL lacks an outbound ephemeral-port rule. Fix them:

```bash
aws ec2 authorize-security-group-ingress --group-id sg-0web123 --protocol tcp --port 80 --cidr 0.0.0.0/0
aws ec2 create-network-acl-entry --network-acl-id acl-0abc --egress --rule-number 110 \
  --protocol tcp --port-range From=1024,To=65535 --cidr-block 0.0.0.0/0 --rule-action allow
```

**Verify:** `curl -sv http://<public-ip>/ -o /dev/null` from your laptop shows `HTTP/1.1 200 OK`. On the instance, `ss -ltnp | grep ':80'` shows `0.0.0.0:80` (or `*:80`) owned by nginx.

**What can go wrong:** opening port 80 to `0.0.0.0/0` is fine for a public website, but never do the same for SSH (22) or database ports. Use Session Manager for administration instead.

## What changes if…

**Follow-up:** “Now it works over HTTP. You add HTTPS on 443 and it times out again, but only from your office network. Port 80 still works from the office.”

<details>
<summary>Worked answer</summary>

If 80 works and 443 times out from the same client, routing and the public IP are fine, because they don't depend on the port. So the difference is in a port-specific filter. Check the security group for an inbound 443 rule, and the network ACL for inbound 443, especially if rules were added per port. If those allow 443 from anywhere and only the office fails, the office firewall or proxy may block outbound 443 to unknown hosts. Test from a phone hotspot to separate the two. Flow Logs on the instance's interface show whether the office's 443 packets arrive at all. No record means they never reached AWS.

**Common mistake:** opening all ports (`0-65535`) “to test” and forgetting to close them. It hides the real cause and leaves the instance exposed. Add one specific rule, test, and remove what you don't need.

</details>

## Practice and references

**Exercise:** For each symptom, say which layer is most likely at fault. (a) `curl` returns `Connection refused` within 10 ms. (b) `curl` times out, and Flow Logs show inbound `ACCEPT` and outbound `REJECT` for the same connection. (c) `curl` times out and Flow Logs show nothing for the connection.

<details>
<summary>Answer key</summary>

(a) The host: nothing listening on that port or address, or a host firewall sending a reset.
(b) A stateless network ACL blocking the response. Add an outbound ephemeral-port rule. A security group would allow the response automatically.
(c) The packets never reached the interface. Check the client's own network, the public IP you are using, and the subnet's route to the internet gateway.

</details>

**References**

- Official: [Control subnet traffic with network ACLs](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-network-acls.html) — Reading goal: confirm that network ACLs are stateless and see how responses are handled.
- Official: [Custom network ACLs — ephemeral ports](https://docs.aws.amazon.com/vpc/latest/userguide/custom-network-acl.html) — Reading goal: note which client operating systems use which ephemeral port ranges.
- Official: [Control traffic to your AWS resources using security groups](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-security-groups.html) — Reading goal: read why security groups are stateful.
- Study: [VPC Flow Logs](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs.html) — Reading goal: learn the `action` field and how to spot a stateless ACL rejection.

**Related:** [F-004 what makes a subnet public](F-004-what-makes-a-subnet-public.md)
