# P-043 · Private endpoint works in the hub but not from the spoke: DNS in hub-and-spoke

> “We added a private endpoint for our Azure SQL server and turned off public network access. A VM in the hub can connect. The app in a spoke virtual network now fails with error 47073, ‘the public network interface on this server is not accessible’. The spokes use custom DNS servers in the hub. What's going on and how do you fix it?”

**ID:** P-043 · **Band:** Practitioner · **Technology:** Azure · **Style:** Incident · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Networking, Databases, Security · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **The error is a DNS symptom.** Error 47073 means the client reached the server's *public* endpoint, so its name resolved to the public address, not the private endpoint IP.
- **How private endpoint DNS works:** public DNS has a CNAME from `<server>.database.windows.net` to `<server>.privatelink.database.windows.net`. A private DNS zone named `privatelink.database.windows.net`, linked to a virtual network, overrides that name with the private IP. Only Azure-provided DNS (168.63.129.16) in a linked virtual network sees the private zone.
- **Custom DNS breaks the chain** if it forwards to a public resolver instead of Azure DNS, or runs in a virtual network that isn't linked to the zone.
- **Fix at the hub:** forward to 168.63.129.16 from a virtual network linked to the zone (custom DNS VM, Azure Firewall DNS proxy, or Azure DNS Private Resolver). Then deal with caching.
- **Prove it with `nslookup` or `dig` from the failing client**, and compare with a client that works.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Error 47073 tells me the app reached the SQL server's public endpoint, which is now closed. The connection string didn't change, so the difference is name resolution: the spoke resolves the server name to a public address, while the hub resolves it to the private endpoint IP.

Private endpoint DNS works through a CNAME. Public DNS points `sql-shop-prod.database.windows.net` at `sql-shop-prod.privatelink.database.windows.net`. A private DNS zone called `privatelink.database.windows.net`, linked to a virtual network, holds an A record with the private IP. Only Azure-provided DNS, 168.63.129.16, queried from a linked virtual network, uses that zone. Anyone else follows the public chain.

The hub VM probably uses Azure DNS directly, so it works. The spokes use the custom DNS servers, and I'd bet those forward to a public resolver, so they never see the private zone.

To confirm, I'd run `nslookup` from the app's network and from the hub VM and compare: public address versus 10.x. Then I'd check where the custom DNS forwards and whether its virtual network is linked to the private DNS zone.

The fix is to make the hub DNS forward to 168.63.129.16, either everything or a conditional forwarder for the public zone name `database.windows.net`, from a virtual network that's linked to the zone. Azure DNS Private Resolver is the managed way to do that. Then I'd flush caches, because the public answer may be cached until its TTL runs out. Finally, I'd add a check that resolves each private endpoint name from every spoke, so the next one doesn't surprise us.”

</details>

## How it works and why

**The public CNAME.** For services with private endpoints, Azure creates a CNAME on public DNS that redirects resolution to the `privatelink` name. Connection URLs don't change. The public `privatelink` chain is deliberately resolvable from anywhere, so a successful public lookup only proves the name exists. It doesn't reveal the private IP or grant access.

**The private DNS zone.** Azure SQL Database uses the private DNS zone `privatelink.database.windows.net`. Its A record maps the server name to the private endpoint's IP. The zone only affects clients that query Azure-provided DNS (168.63.129.16) from a virtual network **linked** to the zone.

**Hub-and-spoke scenarios.**
- Without custom DNS, link the private DNS zone to every spoke that needs it.
- With custom DNS or on-premises clients, Microsoft's scenarios put a DNS forwarder (a VM, Azure Firewall, or Azure DNS Private Resolver) in a virtual network linked to the zone. The forwarder sends queries to 168.63.129.16.
- If the custom DNS forwards to an internet resolver, the private zone is invisible and clients get the public address.

**Access is separate from DNS.** With public network access disabled, Azure SQL allows only private endpoint connections. Public connections fail with error 47073. So a DNS mistake now becomes an outage instead of quietly using the public path.

The diagram shows the two resolution paths.

```mermaid
flowchart LR
  APP["App in spoke"] -->|"query sql-shop-prod<br/>.database.windows.net"| HUB["Hub custom DNS"]
  HUB -->|"broken: forward to<br/>public resolver"| PUB["Public DNS chain<br/>CNAME to privatelink,<br/>then public IP"]
  HUB -->|"fixed: forward to<br/>168.63.129.16"| AZ["Azure-provided DNS<br/>in a linked VNet"]
  AZ -->|"privatelink zone<br/>A 10.1.2.4"| PZ["Private DNS zone<br/>privatelink.database.windows.net"]
  PUB -->|"connects to public endpoint"| DENY["Error 47073:<br/>public access disabled"]
  PZ -->|"connects privately"| PE["Private endpoint<br/>10.1.2.4"]
  classDef app fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef dns fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class APP app
  class HUB,AZ,PUB dns
  class DENY bad
  class PZ,PE good
```

## Worked example

**A local DNS lab.** Azure DNS can't run locally, so I modelled the resolution chain with containers on a private Docker network: CoreDNS 1.12.1 as authoritative servers and Unbound as resolvers. The names follow the scenario; the IPs are lab addresses (198.51.100.20 stands in for the public endpoint).

| Lab server | Plays the role of |
| --- | --- |
| CoreDNS `database.windows.net` and `privatelink.database.windows.net` | Public DNS, with the CNAME chain ending at 198.51.100.20 |
| CoreDNS private zone | Private DNS zone with `sql-shop-prod` A `10.1.2.4` |
| Unbound `.16` | Azure-provided DNS in a virtual network linked to the private zone |
| Unbound `.30` | An internet resolver |
| Unbound `.20` | Hub custom DNS, forwarding everything to the internet resolver (broken) |
| Unbound `.21` | Hub custom DNS, forwarding to Azure-provided DNS (fixed) |

**Real output from `dig +noall +answer` against each resolver:**

```text
== resolver 172.30.99.20   (hub DNS -> internet resolver)
sql-shop-prod.database.windows.net. IN CNAME sql-shop-prod.privatelink.database.windows.net.
sql-shop-prod.privatelink.database.windows.net.	IN CNAME dataslice1.eastus.database.windows.net.
dataslice1.eastus.database.windows.net.	IN A 198.51.100.20
== resolver 172.30.99.21   (hub DNS -> Azure-provided DNS)
sql-shop-prod.database.windows.net. IN CNAME sql-shop-prod.privatelink.database.windows.net.
sql-shop-prod.privatelink.database.windows.net.	IN A 10.1.2.4
```

What the output shows:
- **Both paths start with the same public CNAME.** That's why the app's connection string never needs to change.
- **The difference is who answers the `privatelink` name.** The broken path follows public DNS to the public address; the fixed path gets the private zone's A record.
- **The internet resolver on its own (`.30`) gave the same public answer as the broken hub.** That's also what a virtual network *not linked* to the private zone would see.

**Caching.** Two queries to the broken resolver, 5 seconds apart, showed the cached public A record counting down (real output):

```text
dataslice1.eastus.database.windows.net.	53 IN A	198.51.100.20
dataslice1.eastus.database.windows.net.	47 IN A	198.51.100.20
```

After fixing forwarding, resolvers and clients can keep the old answer until its TTL expires. Flush the custom DNS cache and the client cache (or restart the app's connection pool) rather than waiting.

**In Azure, the checks would be** (no commands were run against a subscription):
1. From the app's network: `nslookup sql-shop-prod.database.windows.net`. Expect `10.x` after the fix.
2. The virtual network links on the `privatelink.database.windows.net` zone include the virtual network where the DNS forwarder runs.
3. The forwarder sends `database.windows.net` (or everything) to 168.63.129.16. Microsoft's scenarios say conditional forwarding must use the public zone name, not the `privatelink` one.

## What changes if…

**Follow-up:** “On-premises users also need to reach the database over ExpressRoute. What changes?”

<details>
<summary>Answer</summary>

On-premises clients can't query 168.63.129.16 directly, so:
- **Add a forwarder in Azure** that on-premises DNS can reach, in a virtual network linked to the private zone. Azure DNS Private Resolver's inbound endpoint is the managed option; a DNS VM or Azure Firewall also works.
- **Conditional forwarding on-premises:** forward `database.windows.net` (Microsoft says conditional forwarding must use the public zone name, not `privatelink.database.windows.net`) to that inbound endpoint.
- **One zone, everywhere.** Use a single `privatelink.database.windows.net` zone for all clients. Separate copies drift and give different answers.
- **Routing too.** DNS only returns the IP; the on-premises network must also route to the private endpoint's subnet.

**Common mistake:** "fixing" it with hosts-file entries on servers. It works until the private endpoint's IP changes or a new server is built, and it hides the broken DNS design.

</details>

## Practice and references

**Exercise:** Draw the DNS path for three clients after the fix: (a) a VM in a spoke using the hub's custom DNS; (b) an Azure Function with virtual network integration in another spoke whose virtual network uses Azure-provided DNS but isn't linked to the private zone; (c) an on-premises laptop. Which ones get the private IP, and what would you change for the ones that don't?

<details>
<summary>Answer key</summary>

- **(a)** Private IP: hub DNS forwards to 168.63.129.16 from a linked virtual network.
- **(b)** Public IP. Azure-provided DNS only applies private zones linked to the *querying* virtual network. Fix: link the zone to that spoke, or set the spoke's DNS servers to the hub forwarder.
- **(c)** Private IP only if on-premises DNS conditionally forwards to the Azure DNS Private Resolver inbound endpoint (or another forwarder in a linked virtual network) and the network routes to the private endpoint subnet.

</details>

**References**

- Official: [Azure Private Endpoint private DNS zone values](https://learn.microsoft.com/en-us/azure/private-link/private-endpoint-dns) — Reading goal: learn the CNAME mechanism and the zone name for each service.
- Official: [Azure Private Endpoint DNS integration scenarios](https://learn.microsoft.com/en-us/azure/private-link/private-endpoint-dns-integration) — Reading goal: compare the hub-and-spoke, custom DNS and on-premises scenarios.
- Official: [Azure SQL connectivity settings](https://learn.microsoft.com/en-us/azure/azure-sql/database/connectivity-settings?view=azuresql) — Reading goal: learn what disabling public network access does and the error 47073 message.
- Study: [What is Azure DNS Private Resolver?](https://learn.microsoft.com/en-us/azure/dns/dns-private-resolver-overview) — Reading goal: understand inbound and outbound endpoints for hybrid DNS.

**Related:** [S-036 Kubernetes DNS ndots latency](../03-senior/S-036-kubernetes-dns-ndots-latency.md) · [L-008 Transit Gateway, PrivateLink or Lattice](../04-lead/L-008-transit-gateway-privatelink-or-lattice.md)
