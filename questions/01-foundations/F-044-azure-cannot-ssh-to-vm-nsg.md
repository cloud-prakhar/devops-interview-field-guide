# F-044 · Can't SSH to an Azure VM: reading network security groups

> “A developer says they can't SSH to a new Linux VM in Azure. The connection just times out. The subnet's network security group has a rule allowing port 22 from the office. Walk me through how you'd find the problem.”

**ID:** F-044 · **Band:** Foundations · **Technology:** Azure · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Networking, Security · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **A timeout points to the network path.** "Connection refused" or an authentication error means you reached the VM. A timeout usually means something dropped the packets.
- **Both NSGs count.** A network security group (NSG) can be attached to the subnet, to the VM's network interface (NIC), or both. For inbound traffic Azure evaluates the subnet NSG first, then the NIC NSG, and **both** must allow the traffic.
- **Priority and first match.** Lower priority numbers win, and processing stops at the first matching rule. Every NSG ends with the default `DenyAllInBound` at priority 65500.
- **Use Azure's tools, not guesses:** effective security rules on the NIC, and Network Watcher's IP flow verify, which names the exact rule that allows or denies a packet.
- **Check the source IP.** "From the office" only works if the developer's traffic really comes from the office IP.
- **Fix it narrowly.** Don't open port 22 to the internet. Prefer Azure Bastion or a private path.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A timeout rather than 'connection refused' tells me the packets are probably being dropped before they reach sshd, so I'd start with the network path.

First, I'd confirm the basics: the VM is running, it has the public IP the developer is using, and their traffic really comes from the office address in the rule. If they're on home Wi-Fi or a VPN with a different egress IP, the rule won't match.

Then I'd remember that NSGs can sit in two places, on the subnet and on the NIC. For inbound traffic Azure checks the subnet NSG and then the NIC NSG, and both have to allow it. A common surprise is an NSG on the NIC, often created along with the VM, which has only the default rules. Its `DenyAllInBound` at priority 65500 drops SSH even though the subnet allows it.

Rather than reading rules by eye, I'd look at the NIC's effective security rules, which combine both NSGs. Then I'd run IP flow verify in Network Watcher for TCP from the developer's IP to the VM's private IP on port 22. It returns allowed or denied and the name of the rule that decided it.

The fix is to add a narrow allow rule in the NSG that's blocking, or remove the redundant NIC NSG if the subnet NSG is the standard. Then I'd test again. Longer term, I'd rather use Azure Bastion than expose port 22 at all.”

</details>

## How it works and why

**What an NSG rule contains.**
- Each rule has a priority, source, source ports, destination, destination ports, protocol and an action (Allow or Deny).
- The priority is a number between 100 and 4096. Lower numbers are processed first, and once traffic matches a rule, processing stops.
- Azure adds default rules to every NSG with the lowest priority:
  - `AllowVNetInBound` (65000) allows traffic from within the virtual network;
  - `AllowAzureLoadBalancerInBound` (65001);
  - `DenyAllInBound` (65500) denies everything else.
- NSGs are stateful. If inbound SSH is allowed, the reply traffic is allowed without a separate outbound rule.

**Two places, one path.**
- You can associate an NSG with a subnet, with a NIC, or with both.
- For inbound traffic, Azure processes the subnet's NSG first, then the NIC's. If the subnet NSG denies the traffic, the NIC NSG never sees it.
- Microsoft's own example: to allow port 80 to a VM with NSGs in both places, *both* NSGs must include an allow rule.
- For outbound traffic, the order is reversed: NIC NSG first, then subnet NSG.

**The two diagnostic tools.**
- **Effective security rules** for a NIC aggregate the rules from the NIC's NSG and the subnet's NSG, so you see everything that applies in one place.
- **IP flow verify** (Network Watcher) takes a direction, protocol, local and remote IP, and ports. It returns *Access allowed* or *Access denied*, plus the name of the rule and NSG that decided it.

The diagram traces the developer's packet through both NSGs.

```mermaid
flowchart LR
  DEV["Developer<br/>source IP?"] -->|"TCP 22"| PIP["VM public IP"]
  PIP --> SN{"Subnet NSG<br/>(evaluated first)"}
  SN -->|"Allow-SSH-Office 300<br/>matches office IP"| NIC{"NIC NSG<br/>(evaluated second)"}
  SN -->|"no match: DenyAllInBound 65500"| DROP1["Dropped:<br/>timeout"]
  NIC -->|"only default rules:<br/>DenyAllInBound 65500"| DROP2["Dropped:<br/>timeout"]
  NIC -->|"allow rule added"| VM["sshd on VM"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef nsg fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class DEV,PIP src
  class SN,NIC nsg
  class DROP1,DROP2 bad
  class VM good
```

## Worked example

**The setup** (hypothetical names and documentation-range IPs):
- VM `vm-app-01`, private IP `10.0.1.10`, in subnet `snet-app`.
- Subnet NSG `nsg-subnet` has `Allow-SSH-Office` at priority 300, allowing TCP 22 from `203.0.113.10/32`.
- The VM was created with its own NIC NSG, `nsg-nic`, holding only the default rules.

**Step 1: model the evaluation locally.** This toy Python script reproduces the documented order (subnet first, then NIC; lowest priority wins; first match stops). It isn't an Azure API. Real output from running it:

```text
1. Office IP, NIC NSG has only defaults
  nsg-subnet -> Allow by nsg-subnet/Allow-SSH-Office (priority 300)
  nsg-nic    -> Deny  by nsg-nic/DenyAllInBound (priority 65500)
  result: Deny
2. Home IP, after NIC NSG fixed
  nsg-subnet -> Deny  by nsg-subnet/DenyAllInBound (priority 65500)
  result: Deny
3. Office IP, after NIC NSG fixed
  nsg-subnet -> Allow by nsg-subnet/Allow-SSH-Office (priority 300)
  nsg-nic    -> Allow by nsg-nic/Allow-SSH-Office (priority 310)
  result: Allow
4. Jump host inside the VNet (10.0.1.4)
  nsg-subnet -> Allow by nsg-subnet/AllowVnetInBound (priority 65000)
  nsg-nic    -> Allow by nsg-nic/AllowVnetInBound (priority 65000)
  result: Allow
```

Case 1 is the incident. Case 2 shows the second trap: even with both NSGs fixed, a developer working from home is still blocked. Case 4 explains why "it works from the jump box": `AllowVNetInBound` allows traffic from inside the virtual network.

**Step 2: confirm in Azure.** These are the real commands (their arguments were checked with `--help` in the Azure CLI 2.94.1 container; they weren't run against a subscription):

```bash
az network nic list-effective-nsg --resource-group rg-app-dev --name vm-app-01-nic
az network watcher test-ip-flow --resource-group rg-app-dev --vm vm-app-01 \
  --direction Inbound --protocol TCP --local 10.0.1.10:22 --remote 203.0.113.10:*
```

Illustrative result, not captured from Azure: access `Deny`, rule `DenyAllInBound` in `nsg-nic`. That points straight at the NIC NSG.

**Step 3: fix and verify.** Either add an allow rule for TCP 22 from `203.0.113.10/32` to `nsg-nic`, or dissociate `nsg-nic` if the team's standard is to filter at the subnet. Re-run IP flow verify and expect `Allow`. Then try SSH.

## What changes if…

**Follow-up:** “IP flow verify now says *Allow*, but SSH still times out. What next?”

<details>
<summary>Answer</summary>

The NSGs are no longer the problem, so look at the rest of the path:
- **The address.** Is the developer connecting to the right public IP, and is it still attached to this VM's NIC?
- **Other filtering.** A firewall appliance or route table (user-defined routes) can send traffic somewhere else. Check the NIC's effective routes. Also check for a corporate firewall blocking outbound port 22 on the developer's side.
- **The VM itself.** Is sshd running and listening on port 22? Is a host firewall (for example, `ufw` or `nftables`) dropping it? Boot diagnostics and the serial console help when you can't log in.
- **Change the access pattern.** Azure Bastion connects to VMs using their private IP, so the VM doesn't need a public IP and you don't need port 22 open to the internet.

**Common mistake:** "fixing" it with a rule allowing port 22 from `Any` (the whole internet) at priority 100. It hides the real cause and exposes SSH to constant scanning.

</details>

## Practice and references

**Exercise:** A subnet NSG has these inbound rules: priority 200 Deny TCP 22 from `Internet`; priority 300 Allow TCP 22 from `203.0.113.10/32`. There is no NIC NSG. Can the office (203.0.113.10) SSH to the VM? Can a VM inside the same virtual network? Fix the rules so the office can connect.

<details>
<summary>Answer key</summary>

- **Office:** no. `Internet` is a service tag covering public addresses outside the virtual network, so 203.0.113.10 matches the priority 200 deny first and processing stops. The 300 allow is never reached.
- **VM in the same virtual network:** yes. The source isn't in `Internet`, so neither custom rule matches; `AllowVNetInBound` (65000) allows it.
- **Fix:** give the specific allow a lower number than the broad deny, for example Allow from `203.0.113.10/32` at 150, keeping the deny at 200. (The deny is redundant anyway, because `DenyAllInBound` already blocks everything else.)

</details>

**References**

- Official: [Azure network security groups overview](https://learn.microsoft.com/en-us/azure/virtual-network/network-security-groups-overview) — Reading goal: learn rule properties, priority 100–4096, first-match processing and the default rules.
- Official: [How network security groups filter network traffic](https://learn.microsoft.com/en-us/azure/virtual-network/network-security-group-how-it-works) — Reading goal: learn the subnet-then-NIC order for inbound traffic and why both must allow.
- Official: [IP flow verify overview](https://learn.microsoft.com/en-us/azure/network-watcher/ip-flow-verify-overview) — Reading goal: see what IP flow verify takes and returns.
- Official: [What is Azure Bastion?](https://learn.microsoft.com/en-us/azure/bastion/bastion-overview) — Reading goal: see how to reach VMs without public IPs or open SSH ports.
- Study: [Diagnose a virtual machine network traffic filter problem](https://learn.microsoft.com/en-us/azure/virtual-network/diagnose-network-traffic-filter-problem) — Reading goal: practise reading effective security rules.

**Related:** [F-005 Web server unreachable on EC2](F-005-web-server-unreachable-on-ec2.md) · [L-042 A bad sshd config locks out the fleet](../04-lead/L-042-ansible-bad-sshd-config-locks-out-fleet.md)
