# S-059 · 24,000 shards for 9 terabytes: repair an Elasticsearch cluster

> “Our logging cluster has six data nodes and 300 GB of new logs a day. Each of 40 services gets its own daily index with ten primary shards and one replica, kept for 30 days. The cluster is slow, sometimes yellow, and last week it stopped accepting logs. Decide how to change shards, replicas and lifecycle, and show me the numbers.”

**ID:** S-059 · **Band:** Senior · **Technology:** Monitoring and Observability · **Style:** Decision · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Databases, Performance, Reliability, Cost · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **You calculate the average shard size first,** and compare it with the recommended 10–50 GB.
- **You connect the outage with a mechanism:** a disk watermark or the shard limit, not “Elasticsearch is unstable”.
- **Replicas and snapshots solve different problems.** You can explain what *yellow* means.
- **Rollover by size instead of by day,** and you know that the age in a lifecycle policy counts from rollover.
- **You reduce the bytes with mappings,** not only with more disks.
- **A safe order:** stabilise, change new data, let old data expire.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The arithmetic shows the problem. 40 services × 10 primaries × 2 copies is 800 shards a day, and 24,000 in 30 days. That's 4,000 for each node, when the default limit is 1,000. So somebody must have raised the limit. And each primary has less than 1 GB, when the recommendation is 10 to 50. Every shard costs memory and management, no matter how small it is.

Why did it stop accepting logs? Two candidates. A full disk: at 95%, Elasticsearch makes the indexes on that node read-only. Or the shard limit was reached and the new daily indexes couldn't be created. The log and the time tell me which. If it happened right at midnight UTC, I'd suspect the shard limit.

Yellow means that a replica isn't assigned. All data is there, but one more failure could lose some. The allocation explain API gives the reason.

My design: one data stream for services with the same fields, not one index per service per day. The service is a field. Rollover at 50 GB per primary shard, or after one day. 300 GB a day is then six primaries and six replicas. In 30 days that's about 360 shards instead of 24,000.

After rollover, the index moves to cheaper nodes after two days, gets merged, and is deleted 30 days after the rollover. One replica stays for as long as we want to survive a node failure. And snapshots go to object storage, because a replica also copies a mistaken delete.

I'd change the template for new data only, and let the old data expire. After 30 days the cluster is clean, without a risky mass migration.”

</details>

## How it works and why

**Assumptions:** self-managed Elasticsearch 9 with a Basic licence, 300 GB of new primary data a day, 95% of searches look at the last two days.

**Terms with consequences:**

- **Primary shard:** a part of the index that accepts writes. Its number is fixed when the index is created.
- **Replica:** a copy on *another* node. It protects against node failure and helps with searches, but doubles the storage. You can change the number at any time.
- **Rollover:** the data stream starts a new index. This is your regular chance to correct a wrong number of primaries.

**Why many small shards hurt.** Each shard is a complete search engine with its own files and metadata. The master nodes track every one of them, and a search asks all the relevant ones. Elastic's guide says that searching a thousand 50 MB shards is substantially more expensive than one 50 GB shard with the same data. Very large shards have a different problem: recovery after a failure takes long. Hence 10–50 GB and fewer than 200 million documents for each.

**What a full disk does.** The default thresholds are:

| Disk used | Reaction |
| --- | --- |
| 85% | No new replicas on this node |
| 90% | Shards are moved away |
| 95% | Indexes with a shard on this node become read-only |

The block disappears by itself once usage falls below the high threshold (90%). In the meantime, new logs wait in Logstash and in the files.

**The new life of an index.** Orange is expensive and fast, blue is cheaper, purple is the independent copy. The time next to each arrow counts from *rollover*, not from the creation of the index.

```mermaid
flowchart LR
  L["300 GB a day<br/>all services"] -->|"write"| H["Hot: fast SSD<br/>6 primaries + 6 replicas"]
  H -->|"rollover: 50 GB per primary<br/>or 1 day"| W["Warm, after 2 days<br/>merged to 1 segment, read-only"]
  W -->|"30 days after rollover"| X["Deleted"]
  H -->|"nightly"| S[("Snapshots in<br/>object storage")]
  W -->|"nightly"| S
  S -->|"restore after an error"| W
  classDef hot fill:#fed7aa,stroke:#ea580c,color:#7c2d12
  classDef warm fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef snap fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef gone fill:#f1f5f9,stroke:#475569,color:#0f172a
  class L,X gone
  class H hot
  class W warm
  class S snap
```

**The decision:**

| Option | Shards after 30 days | Advantage | Disadvantage | Decision |
| --- | ---: | --- | --- | --- |
| Add nodes, change nothing | 24,000 | Quick | 24 data nodes just for the shard limit | No |
| Daily index per service, 1 primary | 2,400 | Simple, separate deletion for each service | 7.5 GB on average, still small | Only for special cases |
| Shared data stream, rollover by size | about 360 | Right size without planning | Needs the same fields, access by document | **Yes** |

I'd keep a separate data stream when retention or access rights are really different, for example for audit logs. Not simply because it's another service.

**Shorter retention is also an option.** Cold and frozen tiers with *searchable snapshots* reduce local storage even more, but require an Enterprise licence.

## Worked example

**1. Before and after:**

| | Before | After |
| --- | ---: | ---: |
| Primaries a day | 400 | 6 |
| Shards after 30 days, with replica | 24,000 | 360 |
| Shards per data node (6 nodes) | 4,000 | 60 |
| Average size of a primary | 0.75 GB | up to 50 GB |
| Total storage | 18 TB | 18 TB, before compression |

The number of shards doesn't change the storage. That needs step 4.

**2. Diagnose** with read-only requests:

```text
GET _cluster/health?filter_path=status,unassigned_shards,active_shards
GET _cat/allocation?v&h=node,shards,disk.percent
GET _cat/shards?v&h=index,shard,prirep,store,node&s=store:asc
GET _cluster/allocation/explain
```

I reproduced “yellow” with OpenSearch 3.10, the open-source fork of Elasticsearch, because these basic requests are the same there. An index with one replica, on a single node:

```text
{"status":"yellow","unassigned_shards":1}
"decider":"same_shard", "explanation":"a copy of this shard is already allocated to this node …"
```

A primary and its replica never share a node. After I started a second node, the status went to green by itself:

```text
index  shard prirep state   node
logs-a 0     p      STARTED os1
logs-a 0     r      STARTED os2
```

**3. Lifecycle and template** (Elasticsearch 9 syntax from the documentation, not run by me):

```text
PUT _ilm/policy/logs-30d
{ "policy": { "phases": {
    "hot":    { "actions": { "rollover": { "max_primary_shard_size": "50gb", "max_age": "1d" } } },
    "warm":   { "min_age": "2d",  "actions": { "forcemerge": { "max_num_segments": 1 } } },
    "delete": { "min_age": "30d", "actions": { "delete": {} } }
} } }

PUT _index_template/logs-shop
{ "index_patterns": ["logs-shop-*"], "data_stream": {}, "priority": 500,
  "template": {
    "settings": { "number_of_shards": 6, "number_of_replicas": 1,
                  "index.lifecycle.name": "logs-30d" },
    "mappings": { "dynamic": false, "properties": {
      "message": { "type": "match_only_text" },
      "log": { "properties": { "level": { "type": "keyword" } } },
      "trace": { "properties": { "id": { "type": "keyword" } } },
      "service": { "properties": { "name": { "type": "keyword" }, "version": { "type": "keyword" } } },
      "app": { "properties": { "status": { "type": "short" }, "duration_ms": { "type": "integer" } } } } } } }
```

With `dynamic: false`, a field that isn’t in the list is stored but can’t be searched, so agree on the list with the teams first. Data moves to the warm nodes automatically if they have the role `data_warm`. With a maximum age of one day, the oldest event is deleted after 30 to 31 days. If the legal limit is exactly 30 days, set `min_age` to 29 days.

**4. Make the data smaller.** 37,678 real log events from the lab, one shard, merged to one segment, measured on OpenSearch 3.10:

| Index settings | Size | |
| --- | ---: | ---: |
| Automatic mapping | 9.51 MB | 100% |
| `best_compression` | 8.23 MB | 87% |
| `best_compression` and explicit mapping | 4.29 MB | **45%** |
| Automatic mapping, but 50 shards | 11.1 MB | 117% |

The automatic mapping stores each text twice, as `text` and as `keyword`. `match_only_text` is meant for log messages: smaller, but without ranking by relevance. Your numbers will differ, so measure with your own data. Elasticsearch 9 also uses the `logsdb` mode for new logs data streams. According to Elastic, it reduces storage by up to 60%, for 10–20% less indexing performance.

If we also reached 45%, 18 TB would become about 8 TB.

**5. The order of changes:**

1. **Stabilise today:** free up disk space by deleting the oldest indexes, after checking with the owners. Don't set replicas to zero for all.
2. **Snapshots:** switch them on, and restore one index as a test.
3. **New template** for two services. Compare size and search time for a week.
4. **All services.** The old indexes expire on their own within 30 days.
5. **Set the shard limit back** to its default, so that it warns again.

**Stop or go back** if indexing slows down, rejections increase, or a service gets mapping errors. Since only new indexes are affected, going back means the old template and a rollover.

## What changes if…

**Follow-up:** “With one replica, can we lose a zone? The six nodes are spread over three zones. And finance asks if we could save the replica in the warm tier.”

<details>
<summary>Worked answer</summary>

**Losing a zone:** only if primary and replica are in different zones. Elasticsearch doesn't know zones on its own. I'd set a node attribute, and `cluster.routing.allocation.awareness.attributes: zone`. The master-eligible nodes must be in three zones too, so that a majority remains.

After a zone fails, Elasticsearch tries to create the missing copies on the remaining four nodes. They need free disk space for that: a third of 18 TB is 6 TB. If they don't have it, they run into the watermarks, and one failure becomes two. So either plan the space, or use *forced awareness*, which leaves the copies unassigned until the zone is back.

**Saving the replica in warm:** possible, and it saves nearly half. But if a node dies, its part of the older logs is gone until it's restored from a snapshot. Searches return partial results. For debug logs, I'd accept that. For logs that we need in an investigation, I wouldn't. The restore must be tested first, and its duration written down.

**Common mistake:** treating a replica as a backup. A wrong lifecycle policy or a mistaken delete is applied to all copies in the same second. Only a snapshot helps there.

</details>

## Practice and references

**Exercise:** Another team has a data stream with 20 GB a day, 1 primary, 1 replica, rollover `max_primary_shard_size: 50gb` *or* `max_age: 30d`, and `delete` with `min_age: 30d`. How old can the oldest event be when it's deleted? How many shards are there? A security rule says that nothing may be older than 45 days. Is that kept?

<details>
<summary>Answer key</summary>

- 50 GB is reached after 2.5 days, so rollover is every 2.5 days, by size.
- The age counts from rollover: the oldest event is 2.5 + 30 = **32.5 days** old. The rule is kept.
- About 30 / 2.5 = 12 finished indexes and one active one: 13 × 2 = **26 shards**, each up to 50 GB. Good.

**The trap:** if the volume falls, for example to 0.5 GB a day, 50 GB aren't reached and the rollover happens after 30 days. Then the oldest event is 30 + 30 = **60 days** old, and the rule is broken, without any change to the configuration. For a legal limit, set `max_age` so that `max_age` + `min_age` stays below it, here for example 7 + 30.

</details>

**References**

- Official: [Size your shards](https://www.elastic.co/docs/deploy-manage/production-guidance/optimize-performance/size-shards) — Reading goal: find the guidelines for size and documents, and the shard limit per node.
- Official: [Index lifecycle phases and actions](https://www.elastic.co/docs/manage-data/lifecycle/index-lifecycle-management/index-lifecycle) — Reading goal: see which actions each phase allows, and how `min_age` is counted.
- Official: [Fix watermark errors](https://www.elastic.co/docs/troubleshoot/elasticsearch/fix-watermark-errors) — Reading goal: learn the three thresholds and how the write block is removed.
- Official: [Red or yellow cluster status](https://www.elastic.co/docs/troubleshoot/elasticsearch/red-yellow-cluster-status) — Reading goal: use the allocation explain API to find the reason.
- Official: [Shard allocation awareness](https://www.elastic.co/docs/deploy-manage/distributed-architecture/shard-allocation-relocation-recovery/shard-allocation-awareness) — Reading goal: compare normal and forced awareness.
- Official: [Tune for disk usage](https://www.elastic.co/docs/deploy-manage/production-guidance/optimize-performance/disk-usage) — Reading goal: make a list of mapping changes to test.
- Study: [Logs data streams and logsdb](https://www.elastic.co/docs/manage-data/data-store/data-streams/logs-data-stream) — Reading goal: check when `logsdb` is active, and what it costs.

**Related:** [P-060 the pipeline that feeds this cluster](../02-practitioner/P-060-centralized-logging-filebeat-logstash-elasticsearch.md) · [L-058 a logging platform for terabytes a day](../04-lead/L-058-enterprise-logging-platform-terabytes-daily.md) · [S-002 capacity after losing a zone](S-002-capacity-for-zone-loss.md)
