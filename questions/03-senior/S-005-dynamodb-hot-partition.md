# S-005 · Why is DynamoDB throttling when the table is far below its capacity?

> “Our DynamoDB table is provisioned for 20,000 write units and the graph shows 6,000 used, yet writes are throttled every evening during a flash sale. What's going on and how do you fix it?”

**ID:** S-005 · **Band:** Senior · **Technology:** AWS · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Databases, Performance · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You know that table-level capacity isn't the only limit: **each partition** serves at most 3,000 read units and 1,000 write units per second. A hot key throttles while the table average looks fine.
- You find the hot key with **CloudWatch Contributor Insights for DynamoDB** rather than guessing.
- You know what **adaptive capacity** can and can't do: it rebalances and isolates busy items, but it can't make one key exceed the per-partition limit.
- You fix the **key design** (write sharding, a different partition key, or aggregating before writing), and you think about what that does to reads.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Table capacity is spread across partitions, and each partition can serve at most 1,000 write units a second. If the flash-sale writes all hit one partition key, say a counter item for the sale or `PK = SALE#2026-12`, that one key is capped near 1,000 writes a second no matter how much we provision for the table. So we see throttling at 6,000 total.

I'd confirm with Contributor Insights, which shows the most-accessed and most-throttled keys. If one key dominates, adaptive capacity can't save us, because it can isolate a hot item onto its own partition but can't push a single key past the partition limit.

The fix is in the key design. For a counter, I'd shard writes across, say, 20 keys with a random suffix, `SALE#2026-12#07`, and sum the 20 items when reading, or keep a running total with a stream consumer. If the hot key is actually a natural entity, like all orders under one merchant, I'd add something with higher cardinality to the key, such as order ID, and serve the per-merchant view from a secondary index or a separate aggregate. In the meantime, the client's retries with exponential backoff should be smoothing the throttles, and I'd check they are.”

</details>

## How it works and why

**Partitions and their limits.** DynamoDB stores items in partitions chosen by hashing the partition key. AWS documents that every partition is designed to deliver a maximum of **3,000 read units and 1,000 write units per second**. One write unit is one write per second for an item up to 1 KB; one read unit is one strongly consistent read, or two eventually consistent reads, for an item up to 4 KB. The limit is per partition, whatever capacity mode the table uses, so a table can have plenty of total capacity and still throttle one key.

**Burst and adaptive capacity.** DynamoDB keeps some unused capacity as **burst capacity** for short spikes. **Adaptive capacity** is enabled automatically, at no cost. It lets busy partitions use more of the table's capacity, and it can **isolate frequently accessed items** so they don't share a partition with other hot items. What it can't do is make one partition key value go beyond the per-partition maximum. A single counter item written 3,000 times a second will throttle regardless.

**Finding the hot key.** CloudWatch Contributor Insights for DynamoDB reports the most accessed and throttled items in a table or global secondary index. It has a mode that only processes events when throttling occurs, which is cheaper when you only care about throttles. The CloudWatch metric `WriteKeyRangeThroughputThrottleEvents` counts throttles caused by exceeding a partition's limit, as opposed to `WriteProvisionedThroughputThrottleEvents` for the table's provisioned capacity. When the first rises and the second stays flat, you have a hot key, not too little capacity.

**Fixing the design.**
- **Random-suffix write sharding:** append a suffix from 1 to N to the key, so writes spread over N partitions. Reads must query all N and combine. AWS's sharding guidance describes this, and also **calculated** suffixes, derived from something you query by, so a reader can compute which shard to read.
- **Higher-cardinality key:** if the key is too coarse, such as a date or a merchant ID, make the item key something unique, like order ID, and build the coarse view with a global secondary index (GSI). Watch out: a GSI with a coarse partition key can itself become hot, and AWS documents that when a GSI lacks write capacity, writes to the base table are throttled too.
- **Aggregate before writing:** buffer increments in a queue or stream and write totals every second, so 3,000 tiny writes become one.

The diagram contrasts one hot key with sharded keys. Red is the throttled partition, green shows writes spread across partitions.

```mermaid
flowchart LR
  subgraph Before["Before: single key"]
    W1["Flash-sale writers<br/>3,000 writes/s"] -->|"PK = SALE#2026-12"| P1["Partition 1<br/>limit 1,000 WCU/s<br/>throttled"]
  end
  subgraph After["After: 20 shards"]
    W2["Flash-sale writers<br/>3,000 writes/s"] -->|"SALE#2026-12#01..07"| PA["Partition A<br/>~1,050/s spread over its keys"]
    W2 -->|"SALE#2026-12#08..14"| PB["Partition B"]
    W2 -->|"SALE#2026-12#15..20"| PC["Partition C"]
    PA & PB & PC -->|"Reader sums 20 items"| R["Sale total"]
  end
  classDef hot fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  class P1 hot
  class PA,PB,PC,R ok
  class W1,W2 src
```

The partitions in the “after” picture are illustrative: DynamoDB decides placement by hash, and adaptive capacity can split busy partitions further. The point is that no single key value now needs more than about 150 writes a second.

## Worked example

**Confirm the hot key** (enabling Contributor Insights adds a CloudWatch charge; you can disable it after the investigation):

```bash
aws dynamodb update-contributor-insights --table-name orders \
  --contributor-insights-action ENABLE --contributor-insights-mode THROTTLED_KEYS
aws dynamodb describe-contributor-insights --table-name orders
```

Illustrative result from the Contributor Insights “most throttled keys” graph during the sale:

| Partition key | Throttled requests (5 min) | Share |
| --- | --- | --- |
| `SALE#2026-12` | 41,200 | 97% |
| `MERCHANT#882` | 900 | 2% |

**The arithmetic:** the sale counter receives about 3,000 increments per second at peak, three times one partition's 1,000 write-unit limit. With 20 shards each key gets ~150 writes a second, well inside the limit even if several shards share a partition.

**Sharded write and read** (Python with boto3, illustrative):

```python
import random
from boto3.dynamodb.conditions import Key

SHARDS = 20

def record_sale(table, sale_id, amount_cents):
    shard = random.randint(1, SHARDS)
    table.update_item(
        Key={"pk": f"SALE#{sale_id}#{shard:02d}", "sk": "TOTAL"},
        UpdateExpression="ADD total_cents :a, orders :one",
        ExpressionAttributeValues={":a": amount_cents, ":one": 1},
    )

def sale_total(table, sale_id):
    total = 0
    for shard in range(1, SHARDS + 1):
        item = table.get_item(Key={"pk": f"SALE#{sale_id}#{shard:02d}", "sk": "TOTAL"}).get("Item")
        if item:
            total += int(item["total_cents"])
    return total
```

Reading costs 20 small reads instead of 1. That is cheap, and if the total is shown on a busy page, cache it for a few seconds.

## What changes if…

**Follow-up:** “Product wants the live total to be exact and visible to thousands of viewers every second. Does sharding still work?”

<details>
<summary>Worked answer</summary>

Separate the write path from the read path. Writes stay sharded. For readers, don't fan out 20 reads per viewer per second; that's how you create a hot *read* key instead. Run one aggregator (a scheduled job, or a stream consumer on DynamoDB Streams) that sums the shards every second and writes one `SALE#…#TOTAL` item, then serve that from a cache or a CDN. “Exact” then means exact as of the last aggregation, typically one second old, which product usually accepts once it's explained. If they truly need exact-at-read, keep the 20-item read, use eventually consistent reads to halve the read cost, and put a short cache in front.

**Common mistake:** raising provisioned capacity or switching to on-demand to “fix” a hot key. Neither changes the per-partition limit, so you pay more and still throttle.

</details>

## Practice and references

**Exercise:** A table's partition key is `date` (one value per day) and the app writes 2,500 events per second, each 0.8 KB. Calculate the write units needed, explain why it throttles, and propose a key design with the number of shards you'd use.

<details>
<summary>Answer key</summary>

Each 0.8 KB write rounds up to 1 KB, so 1 write unit each: 2,500 write units per second, all on one key value, so one partition at most 1,000 can serve it. That's at least 2.5× over the limit before any burst. Use `date#shard` with a suffix from 1 to N. N = 10 gives 250 writes per key per second, leaving headroom for growth to roughly 4×. Better still, if events have a natural unique ID, use `event_id` as the partition key and a GSI keyed by `date#shard` for daily queries. Either way, readers of a whole day query all N shards in parallel.

</details>

**References**

- Official: [Best practices for designing and using partition keys effectively](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html) — Reading goal: learn the per-partition read and write limits and how capacity units are counted.
- Official: [DynamoDB burst and adaptive capacity](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/burst-adaptive-capacity.html) — Reading goal: understand how adaptive capacity isolates hot items, and its limits.
- Official: [Using write sharding to distribute workloads evenly](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-sharding.html) — Reading goal: compare random and calculated suffixes and their effect on reads.
- Study: [CloudWatch Contributor Insights for DynamoDB: how it works](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/contributorinsights_HowItWorks.html) — Reading goal: learn the two modes and what the most-throttled-keys report shows.

**Related:** [P-008 SQS and Lambda order pipeline review](../02-practitioner/P-008-sqs-lambda-order-pipeline-review.md) · [S-004 Aurora failover errors](S-004-aurora-failover-errors.md)
