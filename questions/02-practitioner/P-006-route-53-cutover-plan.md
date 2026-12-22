# P-006 · Cut a public API over to a new load balancer with Route 53

> “`api.example.com` points at our old load balancer with a 24-hour TTL. Next Tuesday we move to a new ALB in a new VPC. How would you plan the DNS cutover so we can back out quickly?”

**ID:** P-006 · **Band:** Practitioner · **Technology:** AWS · **Style:** Decision · **Roles:** Cloud Platform, SRE · **Domains:** Networking, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You **lower the TTL early**, at least one old TTL before the change. You know resolvers may keep the old answer until the old TTL expires, and some clients cache longer or hold connections open.
- You **choose a routing approach** for a reason. Options are a simple swap, **weighted records** for a gradual shift with instant rollback, or **failover records** with health checks. You explain how **alias records** handle TTL.
- You define **success metrics, rollback triggers and a clean-up step**, and you watch both old and new targets during the move.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The 24-hour TTL is the first problem. Resolvers that already cached the record will keep using the old load balancer for up to a day after any change. So at least a day before Tuesday, ideally two, I'd lower the TTL to 60 seconds. After the old TTL has passed everywhere, changes take effect within about a minute.

For the move itself I'd use weighted routing. I'd create two weighted records for `api.example.com` with the same name and type, one pointing at each load balancer. Then shift traffic in steps: about 1% to the new ALB, then 10%, 50% and 100%, watching error rate and p99 latency on both sides between steps. Rollback is just setting the new record's weight back to zero.

They'd be alias records to the ALBs, so Route 53 uses the load balancer's own short TTL rather than one I set. I'd keep the old load balancer running for at least the old TTL after reaching 100%, because some clients and long-lived connections lag behind. Then I'd confirm its request count is near zero, raise the TTL back to something sensible, and decommission.”

</details>

## How it works and why

**How TTL controls change speed.** A recursive resolver that looks up `api.example.com` caches the answer for the record's TTL. Changing the record in Route 53 doesn't update caches that already hold it. They refresh only when their copy expires. So the *old* TTL decides how long the old answer can live after you change anything. Lowering the TTL first, and then waiting out the old TTL, means that by cutover day every cache holds at most a 60-second-old copy.

**Clients that don't follow TTL.** Some runtimes cache DNS longer than the TTL. The JVM's DNS cache is a known example, and AWS's RDS guidance recommends setting the JVM TTL to 60 seconds or less. Long-lived HTTP keep-alive or gRPC connections don't re-resolve until they reconnect. Expect a tail of traffic to the old endpoint, and keep it serving until that tail fades.

**Routing options:**

| Option | How it works | Good for | Rollback |
| --- | --- | --- | --- |
| Simple record swap | Change the value | Low-risk, low-traffic moves | Change it back. Speed is limited by the TTL |
| **Weighted** | Several records with the same name and type; Route 53 answers in proportion to weights (for example 1 and 255 sends 1/256th to the first) | Gradual shift with measurement at each step | Set the new weight to 0 |
| Failover | Primary/secondary records; Route 53 answers with the secondary when the primary's health check fails | Active-passive disaster recovery | Automatic on health. Not designed for gradual migration |

**Weight 0 isn't “off”.** Route 53's documentation notes that a weight-0 record may still receive traffic. If every record with weight > 0 is unhealthy, Route 53 answers with the zero-weighted ones. To truly stop traffic, delete the record.

**Alias records and TTL.** An alias record pointing at an AWS resource, such as an ALB, can't have its own TTL. Route 53 uses the resource's default. This is ideal for the new and old ALBs, but it means the TTL lowering applies to the record you are *replacing* (for example a CNAME to an on-premises load balancer). Plan that lowering explicitly.

**What to watch at each step.** Request count per load balancer (does traffic move in proportion to the weights?), 5xx rate and p99 latency on the new ALB, and backend saturation. Define rollback triggers in advance, for example 5xx > 1% or p99 > 2× baseline for 5 minutes on the new side.

Read the timeline top to bottom. Amber steps are preparation, green steps are the gradual shift, and the red note is the rollback path at every step.

```mermaid
sequenceDiagram
  box rgb(254,243,199) Preparation
  participant Ops as Engineer
  participant R as Route 53
  end
  box rgb(220,252,231) Traffic
  participant Old as Old load balancer
  participant New as New ALB
  end
  Ops->>R: Day -2: lower TTL 86400 to 60
  Note over R: Wait at least the old TTL (24 h)
  Ops->>R: Day 0: weighted records Old 255, New 1
  R-->>New: About 0.4% of new resolutions
  Ops->>R: Weights Old 90, New 10, then 50 / 50
  Ops->>R: Old 0, New 100
  rect rgb(254,226,226)
  Note over Ops,New: Rollback trigger: set New weight to 0, traffic returns within about 1 minute
  end
  Ops->>R: Day +1: delete Old record, restore normal TTL
  Ops->>Old: Decommission after request count is near zero
```

## Worked example

**Assumptions:** hosted zone ID `Z0123EXAMPLE`. The old endpoint is a CNAME to `old-lb.example.net` with TTL 86400. The new target is an ALB alias. AWS CLI v2. IDs are placeholders.

**Step 1: two days before, lower the TTL on the existing record.**

```bash
cat > lower-ttl.json <<'EOF'
{ "Changes": [{ "Action": "UPSERT", "ResourceRecordSet": {
    "Name": "api.example.com", "Type": "CNAME", "TTL": 60,
    "ResourceRecords": [{ "Value": "old-lb.example.net" }] } }] }
EOF
aws route53 change-resource-record-sets --hosted-zone-id Z0123EXAMPLE --change-batch file://lower-ttl.json
dig +noall +answer api.example.com @1.1.1.1      # TTL counts down from 60 once the old cache entry expires
```

**Step 2: on the day, replace the simple record with weighted records.** A name can't have a simple CNAME and weighted records at the same time. Delete and create in **one** change batch, so the swap is atomic. Weighted records also need a `SetIdentifier`. For the alias to the ALB, use the ALB's DNS name and its canonical hosted zone ID from `describe-load-balancers`.

```json
{ "Changes": [
  { "Action": "DELETE", "ResourceRecordSet": { "Name": "api.example.com", "Type": "CNAME", "TTL": 60,
      "ResourceRecords": [{ "Value": "old-lb.example.net" }] } },
  { "Action": "CREATE", "ResourceRecordSet": { "Name": "api.example.com", "Type": "CNAME", "TTL": 60,
      "SetIdentifier": "old", "Weight": 255, "ResourceRecords": [{ "Value": "old-lb.example.net" }] } },
  { "Action": "CREATE", "ResourceRecordSet": { "Name": "api.example.com", "Type": "CNAME", "TTL": 60,
      "SetIdentifier": "new", "Weight": 1, "ResourceRecords": [{ "Value": "new-alb-123.eu-west-1.elb.amazonaws.com" }] } }
]}
```

Here both weighted records are CNAMEs, because all records in a weighted set must have the same type. Once the old endpoint is gone, replace the set with a single **alias A/AAAA** record to the ALB.

**Step 3: shift and verify.** After each weight change, wait about 2× TTL plus several minutes. Compare the ALB's `RequestCount` with the old load balancer's request rate. They should move roughly in proportion to the weights. Check the new ALB's `HTTPCode_Target_5XX_Count` and `TargetResponseTime` p99 against the agreed triggers.

**What can go wrong:** forgetting to wait out the old 24-hour TTL. The first weight change then appears to do nothing for many users, and a rollback appears to do nothing either. Check `dig` against several public resolvers before starting.

## What changes if…

**Follow-up:** “Halfway through, at 50/50, the new ALB's error rate jumps to 4%. What do you do, and how fast does it take effect?”

<details>
<summary>Worked answer</summary>

Roll back immediately: set the `new` record's weight to 0 in one change, and confirm the change status is `INSYNC` with `aws route53 get-change`. New DNS lookups get the old endpoint within about the 60-second TTL. Clients with open keep-alive connections to the new ALB keep using it until they reconnect, so expect the error rate on the new side to decay over a few minutes rather than stop instantly. Meanwhile, investigate with the new side's target logs: is it a backend capacity problem at 50% load, a missing security-group rule for a dependency, or a configuration difference? Fix it, then restart the shift from a low weight.

**Common mistake:** “rolling back” by deleting the new load balancer. Clients still holding its address or connections fail hard, and you lose the evidence. Shift DNS away first, let the traffic drain, then debug.

</details>

## Practice and references

**Exercise:** A record has TTL 3600. At 10:00 you lower it to 60. At 10:30 you change the value. What is the latest time a well-behaved resolver could still return the old value, and what should you have done instead?

<details>
<summary>Answer key</summary>

A resolver that cached the record at 09:59, before the TTL change, keeps it until 10:59. The 10:30 change therefore isn't visible to that resolver until 10:59, so the latest is roughly 11:00. You should have waited at least the old TTL (one hour) after lowering it, changing the value after about 11:00. Then every cache would have refreshed and picked up the 60-second TTL.

</details>

**References**

- Official: [Weighted routing (Route 53)](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy-weighted.html) — Reading goal: understand weight proportions and why weight 0 can still receive traffic.
- Official: [Choosing between alias and non-alias records](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/resource-record-sets-choosing-alias-non-alias.html) — Reading goal: confirm how TTL works for alias records pointing at AWS resources.
- Official: [Choosing a routing policy](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy.html) — Reading goal: compare weighted, failover and the other policies.
- Study: [Failing over a Multi-AZ DB instance — setting the JVM TTL](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.Failover.html) — Reading goal: see a real example of clients caching DNS longer than the TTL and how to fix it.

**Related:** [P-001 three-tier request path](P-001-three-tier-orders-on-aws.md) · [L-001 second region decision](../04-lead/L-001-second-region-for-contractual-rto.md)
