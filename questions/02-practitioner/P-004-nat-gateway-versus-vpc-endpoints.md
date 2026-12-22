# P-004 · NAT gateway or VPC endpoints for AWS traffic?

> “Our NAT gateway bill tripled after we moved a batch platform into private subnets. Most of the traffic is S3 reads and container image pulls. What would you change, and how would you show the saving?”

**ID:** P-004 · **Band:** Practitioner · **Technology:** AWS · **Style:** Decision · **Roles:** Cloud Platform · **Domains:** Networking, Cost, Security · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You **measure first**: which destinations the NAT traffic goes to (Flow Logs, NAT metrics), rather than guessing.
- You know the options and their billing: **gateway endpoints** for S3 and DynamoDB (no additional charge), **interface endpoints** for other services (billed per AZ-hour and per GB), and NAT for real internet traffic. You know ECR image layers come from **S3**.
- You weigh the non-cost effects: route-table changes, private DNS, endpoint policies as a security control, Region limits, and what still needs NAT.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd find out where the bytes go. VPC Flow Logs on the NAT gateway's network interface, grouped by destination, plus the NAT gateway's `BytesOutToSource` metric, tell me how much is S3, ECR and so on versus real internet traffic.

If it's mostly S3, the fix is an S3 gateway endpoint. It's a route-table target, it costs nothing extra, and S3 traffic stops flowing through the NAT, where every gigabyte is billed for processing. DynamoDB has the same kind of endpoint.

Container pulls from ECR need interface endpoints for `ecr.api` and `ecr.dkr`. The image layers themselves are downloaded from S3, so the gateway endpoint takes the bulk of that traffic too. Interface endpoints aren't free: they're billed per hour in each Availability Zone and per gigabyte. So I'd add them only where the volume justifies it.

I'd show the saving with a before-and-after calculation from the measured gigabytes and current prices, then confirm it in Cost Explorer after a week.

Bonus: endpoint policies let me restrict which buckets the platform can reach, which reduces the data-exfiltration risk. The NAT stays for genuine internet calls.”

</details>

## How it works and why

**Three paths from a private subnet to an AWS service:**

| Path | How traffic gets there | Billing model | Notes |
| --- | --- | --- | --- |
| NAT gateway → service's public endpoint | `0.0.0.0/0 → nat-…` | Per NAT-hour **plus per GB processed** | Works for everything. Every byte to S3 is processed and billed |
| **Gateway endpoint** (S3, DynamoDB only) | Prefix-list route `pl-… → vpce-…` in the subnet's route table | **No additional charge** (AWS docs) | Same Region only. Not reachable from on-premises or peered VPCs. Endpoint policy supported |
| **Interface endpoint** (PrivateLink) | Elastic network interfaces in your subnets; private DNS resolves the service name to them | Per endpoint per AZ-hour **plus per GB processed** | Most services. Reachable over VPN or Direct Connect. Endpoint policy supported |

**Why ECR needs S3 too.** ECR's documentation lists the interface endpoints `com.amazonaws.<region>.ecr.api` (registry API) and `ecr.dkr` (Docker pull and push), and says an **S3 gateway endpoint** is required because image layers are stored in S3. With only interface endpoints, layer downloads still go through the NAT. ECS tasks also commonly need the CloudWatch Logs endpoint (`logs`).

**Routing detail.** A gateway endpoint adds a route with the service's **prefix list** as the destination. Longest prefix match makes this route win over `0.0.0.0/0 → NAT` for S3 addresses in that Region. ECR's documentation warns that adding the gateway endpoint can briefly interrupt existing S3 connections, so schedule it.

**Security benefit.** Endpoint policies restrict *which* buckets or actions are reachable through the endpoint. Combined with bucket policies that require `aws:SourceVpce`, they block a compromised workload from copying data to an attacker's bucket over that path. Also block the NAT path to S3, or the endpoint can simply be bypassed.

Read the diagram left to right. Before the change, everything goes through the amber NAT gateway. After it, the green gateway endpoint carries S3 traffic (including ECR layers), the blue interface endpoints carry the ECR API calls, and only real internet traffic still uses the NAT.

```mermaid
flowchart LR
  subgraph PrivateSubnets["Private subnets, batch workers"]
    W["Batch workers and container runtime"]
  end
  W -->|"S3 reads and ECR layers: prefix-list route"| GW["S3 gateway endpoint<br/>no additional charge"]
  W -->|"ecr.api, ecr.dkr via private DNS"| IF["Interface endpoints<br/>per AZ-hour + per GB"]
  W -->|"Everything else: 0.0.0.0/0"| NAT["NAT gateway<br/>per hour + per GB"]
  GW -->|"Same Region"| S3["Amazon S3"]
  IF -->|"PrivateLink"| ECR["Amazon ECR API"]
  NAT -->|"Internet"| Ext["Third-party APIs, OS updates"]
  classDef work fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef free fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef paid fill:#fef3c7,stroke:#d97706,color:#78350f
  class W work
  class GW,S3 free
  class IF,NAT,ECR,Ext paid
```

## Worked example

**1. Measure.** This assumes Flow Logs on the NAT gateway's network interface are delivered to CloudWatch Logs. The output is illustrative.

```text
# CloudWatch Logs Insights over the NAT ENI flow logs, last 7 days
fields @timestamp, dstAddr, bytes
| filter interfaceId = "eni-0nat123example" and dstAddr not like /^10\./
| stats sum(bytes)/1e9 as GB by dstAddr
| sort GB desc | limit 20
```

Match the top destination addresses against the published AWS IP ranges (`ip-ranges.json`, service `S3` or `AMAZON` for your Region). In this example: **~30,000 GB/month to S3 (including ECR layers)**, ~600 GB to the ECR API and registry endpoints, and ~400 GB of real internet traffic.

**2. Calculate.** Rates are **hypothetical round numbers for teaching, not quoted AWS prices**. Use the current VPC and PrivateLink pricing pages for your Region.

| Item | Hypothetical rate |
| --- | --- |
| NAT gateway data processing | 0.045 USD/GB |
| Interface endpoint hourly | 0.01 USD per endpoint per AZ-hour |
| Interface endpoint data processing | 0.01 USD/GB |

- Before: (30,000 + 600 + 400) GB × 0.045 = **USD 1,395/month** NAT processing (plus NAT hourly charges, unchanged).
- After:
  - S3 via the gateway endpoint: USD 0.
  - ECR API via 2 interface endpoints × 3 AZs × 730 h × 0.01 = USD 43.80, plus 600 GB × 0.01 = USD 6.00.
  - Internet via NAT: 400 × 0.045 = USD 18.00.
  - Total ≈ **USD 67.80/month**.
- Saving ≈ **USD 1,327/month**, about 95% of the processing cost.

**Sensitivity:** if ECR API traffic were only 20 GB/month, its interface endpoints would cost ≈ USD 44 versus ≈ USD 0.90 through NAT. Then you'd skip them and keep only the free S3 gateway endpoint, unless you need them for security or compliance reasons.

**3. Implement and verify:**

```bash
aws ec2 create-vpc-endpoint --vpc-id vpc-0batch123 --vpc-endpoint-type Gateway \
  --service-name com.amazonaws.eu-west-1.s3 --route-table-ids rtb-0priva rtb-0privb rtb-0privc
aws ec2 describe-route-tables --route-table-ids rtb-0priva \
  --query 'RouteTables[0].Routes[?DestinationPrefixListId].[DestinationPrefixListId,GatewayId]'
# [["pl-6da54004", "vpce-0abc..."]]                   <- illustrative prefix-list route present
```

After a day, the NAT gateway's `BytesOutToSource` should drop sharply. Within a billing cycle, Cost Explorer filtered on NAT gateway usage types should confirm the saving.

## What changes if…

**Follow-up:** “Some buckets are in another Region. Does the gateway endpoint help?”

<details>
<summary>Worked answer</summary>

No. AWS documents that a gateway endpoint works only for S3 in the **same Region** as the VPC. Traffic to buckets elsewhere still leaves through the NAT gateway, and inter-Region data transfer charges apply on top. Options: replicate or move the data to the workload's Region (S3 Replication), run the workload where the data lives, or accept the cost if volumes are small. Measure the cross-Region share before deciding.

**Common mistake:** adding the endpoint and assuming all S3 traffic is now free. Check the endpoint's coverage with Flow Logs. Also check that a restrictive endpoint policy doesn't silently break access to buckets the platform legitimately needs, such as the ECR layer buckets or OS package repositories hosted in S3.

</details>

## Practice and references

**Exercise:** A VPC sends 2,000 GB/month to DynamoDB, 50 GB/month to AWS Secrets Manager and 5 GB/month to AWS STS through a NAT gateway across 3 AZs. Using the hypothetical rates above, which endpoints would you add, and why?

<details>
<summary>Answer key</summary>

Add the DynamoDB **gateway** endpoint: it saves 2,000 × 0.045 = USD 90/month at no added charge. Secrets Manager and STS would need **interface** endpoints at ~3 × 730 × 0.01 ≈ USD 21.90/month each, while their NAT cost is only ~USD 2.25 and USD 0.23. That doesn't pay on cost alone. Add them only if security requires that these calls never traverse the NAT, or if instances have no NAT at all.

</details>

**References**

- Official: [Gateway endpoints for Amazon S3](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints-s3.html) — Reading goal: confirm there is no additional charge and the same-Region limitation.
- Official: [Amazon ECR interface VPC endpoints](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html) — Reading goal: list the endpoints ECR needs and why the S3 gateway endpoint is required.
- Official: [Access AWS services through AWS PrivateLink](https://docs.aws.amazon.com/vpc/latest/privatelink/privatelink-access-aws-services.html) — Reading goal: note the per-AZ-hour and per-GB billing for interface endpoints.
- Study: [NAT gateways](https://docs.aws.amazon.com/vpc/latest/userguide/vpc-nat-gateway.html) — Reading goal: read the pricing and CloudWatch metrics sections to plan the before-and-after measurement.

**Related:** [F-004 what makes a subnet public](../01-foundations/F-004-what-makes-a-subnet-public.md) · [P-001 three-tier request path](P-001-three-tier-orders-on-aws.md)
