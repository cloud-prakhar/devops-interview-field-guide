# S-006 · Should we cut cross-zone traffic to save money, and what does it cost us in resilience?

> “Our bill shows a five-figure monthly line for data transfer between Availability Zones, mostly from microservices on Kubernetes talking to each other. Finance wants it halved. What would you change, what would you refuse to change, and how much would we save?”

**ID:** S-006 · **Band:** Senior · **Technology:** AWS · **Style:** Decision · **Roles:** Cloud Platform, SRE · **Domains:** Cost, Networking, Performance, Reliability · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You **find** the traffic before fixing it: the Cost and Usage Report (CUR) usage type for data moving between zones, then flow logs or service-mesh metrics to see which services generate it.
- You know the billing shape: traffic between zones in a Region is charged **on both sides**, so every cross-zone gigabyte costs twice the per-direction rate.
- You know the main lever on Kubernetes: Service **`trafficDistribution: PreferSameZone`**, which keeps calls in the caller's zone when healthy endpoints exist there, and its risk: **uneven load** if pods or traffic aren't balanced by zone.
- You keep the **reliability** traffic (database replication, multi-zone spread) and cut the **accidental** traffic (random routing, a NAT gateway in a different zone). You quantify both.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, where is it coming from? I'd filter the CUR for the `DataTransfer-Regional-Bytes` usage type by resource, then use VPC Flow Logs or mesh metrics to rank service pairs by bytes. Usually a few chatty paths dominate.

The arithmetic explains why. With three zones and random routing, about two-thirds of every service-to-service call crosses a zone, and AWS charges for both the bytes leaving and the bytes arriving. So if internal calls move 900 TB a month, about 600 TB crosses zones, and at a hypothetical USD 0.01 per GB in each direction that's around USD 12,000.

The biggest fix is cheap: set `trafficDistribution: PreferSameZone` on the chatty Services, and make sure each zone has enough pods with topology spread constraints, so same-zone routing doesn't overload one zone. Then the boring ones: a NAT gateway per zone with matching routes, and zone-aware reads on anything like Kafka that supports them.

What I'd refuse: collapsing to one zone, or turning off database replication. That's the resilience we pay for. I'd say we can probably cut 70 to 80% of the accidental traffic, show the estimate, and measure for two weeks after the change.”

</details>

## How it works and why

**How it's billed.** The Amazon EC2 pricing page (checked on the verification date) lists data transferred between Availability Zones in the same Region at USD 0.01/GB **in each direction**. Rates vary by Region and change over time, so the figures below are labelled hypothetical. AWS's data-transfer billing guide says cross-zone traffic shows up under the usage type `<Region>-DataTransfer-Regional-Bytes`, and that you are charged for both inbound and outbound traffic on a resource. Be careful: that usage type also covers some other in-Region transfers, so confirm the source with flow logs before you act.

**Why microservices generate so much.** A Kubernetes Service, by default, spreads connections evenly across all ready endpoints in the cluster. If pods are spread evenly across three zones, a random call lands in another zone two times out of three. Every request *and* its response is billed at both ends.

**`trafficDistribution`.** The `spec.trafficDistribution` field on a Service expresses a routing preference:
- `PreferSameZone`: kube-proxy (or another implementation) sends traffic to endpoints in the client's zone. If that zone has no available endpoints, traffic goes cluster-wide.
- `PreferSameNode`: same node first, then same zone, then cluster-wide.
- `PreferClose`: a deprecated alias for `PreferSameZone`.

The Kubernetes docs warn that a Service using traffic distribution will route to the preferred topology **even if some endpoints get much more traffic than others**. If one zone has fewer pods or more callers, those pods can overload. The recommended mitigations are **Pod Topology Spread Constraints** to balance pods across zones, or a separate Deployment per zone when zones see different traffic.

**Other accidental traffic.**
- **NAT gateway in another zone.** AWS's NAT pricing page suggests keeping resources in the same zone as the NAT gateway, or creating one per zone.
- **Message brokers and caches.** Producers must write to a leader that may be anywhere, but some systems let consumers read from a replica in their own zone (Kafka calls this rack awareness). Check what your client supports.
- **Load balancer to targets.** Cross-zone load balancing evens out load and is often worth its cost. Change it only with evidence.

**Traffic you should keep.** Multi-AZ database replication, the spread of pods across zones, and cross-zone fallback when a zone has no endpoints are what let you survive losing a zone (S-002). Cutting them saves money by removing the property you're paying for.

The diagram shows one call path before and after. Red arrows are billed cross-zone hops; green stays in the zone.

```mermaid
flowchart LR
  subgraph AZa["Zone a"]
    FA["frontend pod"]
    CA["cart pod"]
  end
  subgraph AZb["Zone b"]
    CB["cart pod"]
  end
  subgraph AZc["Zone c"]
    CC["cart pod"]
  end
  FA -->|"Default: 1 in 3 calls stays local"| CA
  FA -->|"Default: billed both sides"| CB
  FA -->|"Default: billed both sides"| CC
  FA ==>|"PreferSameZone: all calls while zone a has ready pods"| CA
  classDef pod fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef local fill:#dcfce7,stroke:#15803d,color:#14532d
  class FA pod
  class CA local
  class CB,CC pod
  linkStyle 1,2 stroke:#dc2626,stroke-width:2px
  linkStyle 0,3 stroke:#15803d,stroke-width:2px
```

### Worked cost exercise

All prices are **hypothetical**, using USD 0.01/GB in each direction (USD 0.02 per cross-zone GB in total). Volumes are illustrative, for a cluster spread evenly over three zones.

| Flow | Monthly volume | Cross-zone share before | Cross-zone GB before | Cost before | Change | Cross-zone share after | Cost after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Service-to-service calls | 900 TB | 2/3 | 600,000 | USD 12,000 | `PreferSameZone` + spread constraints | ~10% (fallback, imbalance) | USD 1,800 |
| Pods to NAT gateway in zone a only | 60 TB | 2/3 | 40,000 | USD 800 | NAT gateway per zone (extra hourly charges for 2 gateways, hypothetical USD 70) | 0 | USD 70 |
| Kafka consumers | 150 TB | 2/3 | 100,000 | USD 2,000 | Zone-aware consumer reads | ~10% | USD 300 |
| Database replication (Multi-AZ) | 40 TB | Required | — | Keep | **No change: resilience** | — | — |
| **Total of changed flows** | | | | **USD 14,800** | | | **USD 2,170** |

**Saving:** about USD 12,600 a month (≈ 85% of the changed flows). The “after” share is an assumption; measure it. The only extra running cost is the NAT gateways; the engineering cost is a few days of change plus a load test per zone.

**Risk check before approving:** if zone b has 30% of callers but only 20% of cart pods, then under `PreferSameZone` its cart pods get 1.5× their fair share. Size per zone, or use a Deployment per zone with its own autoscaler.

## Worked example

Turn it on for one chatty Service, after confirming pods are spread by zone:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: cart
spec:
  selector:
    app: cart
  ports:
    - port: 80
      targetPort: 8080
  trafficDistribution: PreferSameZone
---
# In the cart Deployment's pod template
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: topology.kubernetes.io/zone
    whenUnsatisfiable: DoNotSchedule
    labelSelector:
      matchLabels:
        app: cart
```

Check that the EndpointSlices carry zone hints (read-only):

```bash
kubectl get endpointslices -l kubernetes.io/service-name=cart -o yaml | grep -A2 hints
# Illustrative output:
#   hints:
#     forZones:
#     - name: eu-west-1a
```

Measure before and after for two weeks: the CUR `DataTransfer-Regional-Bytes` line, per-pod request rate by zone, and p99 latency. Same-zone calls are usually a little faster too, which is a bonus, not the reason.

## What changes if…

**Follow-up:** “A zone loses half its cart pods during an incident. What does `PreferSameZone` do to the remaining ones?”

<details>
<summary>Worked answer</summary>

Callers in that zone keep sending everything to the remaining local pods as long as at least one is ready, so those pods could take double their normal load. Traffic only spills cluster-wide when the zone has *no* available endpoints. Mitigations: per-zone autoscaling (a Deployment per zone with its own Horizontal Pod Autoscaler), enough headroom per zone, readiness probes that fail under overload so endpoints leave the pool, and an alarm on per-zone request rate per pod. For the most critical paths, you may decide to leave default routing and accept the cost. That's a legitimate, quantified decision.

**Common mistake:** enabling same-zone routing cluster-wide in one change. Do it Service by Service, starting with the highest-traffic pairs, and watch per-zone load after each.

</details>

## Practice and references

**Exercise:** Internal calls move 300 TB a month across 3 evenly used zones. Using a hypothetical USD 0.01/GB each way, compute the monthly cross-zone cost before and after same-zone routing that leaves 15% of traffic crossing zones. Then name one flow you would not change, and why.

<details>
<summary>Answer key</summary>

Before: 300 TB × 2/3 = 200 TB = 200,000 GB × USD 0.02 = **USD 4,000**. After: 300 TB × 15% = 45 TB = 45,000 GB × 0.02 = **USD 900**. Saving USD 3,100 a month (here 1 TB is taken as 1,000 GB for simplicity). Keep database replication between zones (or the spread of replicas), because it is what protects data and availability when a zone fails.

</details>

**References**

- Official: [Amazon EC2 On-Demand pricing — data transfer within the same Region](https://aws.amazon.com/ec2/pricing/on-demand/) — Reading goal: find the current per-direction rate for traffic between zones in your Region.
- Official: [Understanding data transfer charges](https://docs.aws.amazon.com/cur/latest/userguide/cur-data-transfers-charges.html) — Reading goal: learn the usage types that identify cross-zone traffic in the CUR.
- Official: [Virtual IPs and Service proxies — traffic distribution](https://kubernetes.io/docs/reference/networking/virtual-ips/) — Reading goal: understand `PreferSameZone`, its fallback and the overload warning.
- Official: [Pricing for NAT gateways](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-pricing.html) — Reading goal: see AWS's advice for avoiding cross-zone NAT traffic.
- Study: [Topology Aware Routing](https://kubernetes.io/docs/concepts/services-networking/topology-aware-routing/) — Reading goal: compare the legacy annotation with the recommended `trafficDistribution` field.

**Related:** [S-002 capacity for zone loss](S-002-capacity-for-zone-loss.md) · [P-004 NAT gateway versus VPC endpoints](../02-practitioner/P-004-nat-gateway-versus-vpc-endpoints.md)
