# L-058 · Five terabytes of logs a day, and one team can take the platform down

> “Eighty teams send five terabytes of logs a day into one Elasticsearch cluster. Last quarter one team left debug logging on, the cluster fell behind, and nobody could search during an incident. Security also needs a year of audit logs. Design the central logging platform you’d want to run. Give me the sizes, and explain how you’d move eighty teams to it.”

**ID:** L-058 · **Band:** Lead · **Technology:** Monitoring and Observability · **Style:** Architecture · **Roles:** SRE, Cloud Platform · **Domains:** Architecture, Reliability, Security, Performance, Cost · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **A buffer separates collection from search,** and you know how many hours it holds.
- **One team can’t harm the others:** limits, and a decision about what happens above them.
- **You calculate** throughput, buffer, shards and storage from stated assumptions.
- **Audit logs travel separately,** with stricter access and different loss rules.
- **You question whether everything must be searchable** at five terabytes a day.
- **You treat it as a product** with owners, a contract and a migration plan.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The incident shows two missing parts: a buffer and a limit. I'd design around those.

Five terabytes a day is about 58 megabytes a second on average. I'd plan for three times that at peak.

A light agent on each host ships the logs to Kafka. Kafka keeps everything for 24 to 48 hours. Behind it, Logstash parses and writes to Elasticsearch. If Elasticsearch is slow or being upgraded, logs wait in Kafka and nothing is lost. And I can replay them after a parsing mistake.

Every team gets a budget in gigabytes a day. Above it, we don't cut the team off. We first drop debug, then send the rest only to the cheap archive. Errors always go through. That way, one team's debug logging costs that team its search comfort, and not everyone's incident response.

In Elasticsearch, data moves through tiers: three days on fast disks, up to two weeks on cheaper ones, and up to 90 days in object storage. The raw logs also go directly from Kafka to an archive.

Audit logs get their own path: their own topic, their own cluster or at least strictly separate access, storage that can't be changed, and one year. The platform team operates it but can't quietly delete from it.

Before I build this, I'd ask which logs anyone reads. In my design, a team must state an owner, a retention class and a schema. I'd expect the volume to fall noticeably, just because somebody has to decide.

I'd move teams in waves, with both systems running in parallel, and I'd start with one volunteer and the noisiest team.”

</details>

## How it works and why

**Assumptions:** 5 TB of raw logs a day, peak three times the average, compression in Kafka 4:1, index size 0.6 times raw, a platform team of six. The last two ratios must be measured with your own logs before you order anything.

**The flow.** Blue is the normal path, violet the separate audit path, green the storage tiers, and amber the places where a limit protects the others.

```mermaid
flowchart LR
  subgraph SRC["Teams and hosts"]
    A["Filebeat or OTel agent<br/>small disk buffer"]
    AU["Audit sources"]
  end
  subgraph BUF["Buffer: 24 to 48 h"]
    K["Kafka<br/>topics by class, 3 copies"]
    KA["Kafka audit topic<br/>own access rights"]
  end
  subgraph PROC["Processing"]
    L["Logstash pool<br/>parse, redact, limit"]
    D["Dead letter store"]
  end
  subgraph ES["Elasticsearch"]
    H["Hot, 3 d, SSD"]
    W["Warm, 11 d, HDD"]
    F["Frozen, 76 d<br/>object storage"]
  end
  A -->|"TLS, team identity"| K
  AU -->|"TLS"| KA
  K -->|"consumer group 1"| L
  K -->|"consumer group 2: raw"| AR[("Raw archive")]
  L -->|"bulk"| H
  L -->|"rejected events"| D
  H -->|"day 3"| W
  W -->|"day 14"| F
  KA -->|"own pipeline"| WO[("Audit store, 1 year<br/>cannot be changed")]
  KB["Kibana + SSO"] -->|"search"| H
  classDef flow fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef audit fill:#ede9fe,stroke:#7c3aed,color:#2e1065
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef guard fill:#fef3c7,stroke:#d97706,color:#78350f
  class A,K,KB flow
  class AU,KA,WO audit
  class H,W,F,AR store
  class L,D guard
```

**Why each part is there:**

- **Kafka** holds the difference between arrival and processing. Logstash's own disk queue does something similar on a small scale, but its data sits on a single machine and isn't replicated.
- **Two consumer groups** read independently. The archive keeps growing even if parsing is broken.
- **Processing in one pool** gives one place to redact personal data and enforce limits. Sensitive data should still be removed as early as possible, ideally in the application.
- **The dead letter store** receives events that Elasticsearch rejects, for example because of a wrong type. Without it they're lost quietly.
- **Tiers** follow use: most searches concern the last hours.

**What happens above the budget?** This is a policy, so teams must know it in advance:

| Use of the daily budget | Reaction |
| --- | --- |
| 80% | Message to the team with its three loudest sources |
| 100% | Debug and trace lines only go to the archive |
| 150% | Info also only goes to the archive. Warnings and errors stay searchable |
| Always | Audit and security logs are never limited |

**Availability:** three zones, with copies distributed over zones. The platform's own promises: 99.5% of logs searchable within 60 seconds, search available 99.9% of the time, no loss for up to 24 hours of Elasticsearch downtime. The monitoring of the platform mustn't depend on the platform: metrics and alerts run in Prometheus.

**Alternatives, honestly:**

| Option | Choose it when |
| --- | --- |
| This design | Full-text search over many fields is used daily, and a team can operate it |
| Managed service | The team is smaller than about four people, or the location rules allow it |
| Label-based store such as Loki | Searches usually begin with service and time, and storage cost dominates |
| Only an archive with occasional SQL | Logs are kept only for proof |

You can combine them: 80% of the volume in the cheap store, 20% in Elasticsearch.

## Worked example

**1. Size calculation:**

| Quantity | Calculation | Result |
| --- | --- | ---: |
| Average | 5 TB ÷ 86,400 s | 58 MB/s |
| Peak | × 3 | 174 MB/s |
| Kafka, 24 h | 5 TB ÷ 4 × 3 copies | 3.75 TB |
| Kafka, 48 h | × 2 | 7.5 TB |
| Index per day | 5 TB × 0.6 | 3 TB |
| Hot, 3 days | 3 × 3 × 2 copies | 18 TB |
| Warm, 11 days | 3 × 11 × 2 copies | 66 TB |
| Frozen, 76 days | 3 × 76 × 1 copy | 228 TB |
| New primary shards per day | 3 TB ÷ 50 GB | 60 |

Add at least 30% free space for hot and warm. Catching up matters too: after eight hours of downtime at average load, 1.67 TB are waiting. If processing can handle 174 MB/s and 58 are arriving, 116 remain. Catching up takes **four hours**. This is why processing is sized for the peak, not the average.

**Licence check:** the frozen tier uses searchable snapshots, which need an Enterprise licence according to Elastic's documentation. Without one, I'd plan 14 days searchable, and restore older data from snapshots or the raw archive when needed.

**2. What I tested on a small scale:** Filebeat → Logstash 9.6.0 with the disk queue, and Logstash killed hard in the middle. Of 37,678 lines, all 37,678 arrived, none twice. That proves the mechanism, not the throughput. Duplicates are possible in this chain, so give each event a fixed ID if you need to count exactly. I haven't run Kafka or a cluster of this size for this article. A load test with your own logs belongs in phase 1.

**3. The processing (excerpt; follows the documentation, not run):**

```ruby
input {
  kafka {
    bootstrap_servers => "kafka-1:9093,kafka-2:9093,kafka-3:9093"
    topics_pattern    => "logs\.app\..*"
    group_id          => "logstash-app"
    security_protocol => "SSL"
    codec             => json
  }
}
filter {
  if [log][level] == "debug" and [team_over_budget] == "true" { drop {} }
  mutate { remove_field => ["[customer][email]", "[http][request][headers][authorization]"] }
}
output {
  elasticsearch {
    hosts       => ["https://es-ingest:9200"]
    data_stream => "true"
    api_key     => "${ES_API_KEY}"
  }
}
```

`team_over_budget` comes from an earlier step that looks up the day's usage. Dropping here is safe, because the raw archive has its own consumer group.

**4. The contract with each team.** A short file in the team's repository creates the topic, rights, budget and retention:

```yaml
team: payments
owner: payments-oncall
class: standard          # standard | short | audit
budget_gb_per_day: 60
schema: ecs-v1           # timestamp, level, service, trace.id, message
personal_data: none
```

**5. Migration:**

| Phase | Content | Done when |
| --- | --- | --- |
| 1, 6 weeks | Platform, load test with 3× peak, one volunteer | Eight hours of Elasticsearch downtime rehearsed without loss |
| 2, 4 weeks | Audit path, reviewed by security | Deletion attempt fails, access is logged |
| 3, 6 weeks | The five loudest teams (often half the volume) | Volume of these teams −30% |
| 4, 12 weeks | The rest in waves of 15, in parallel for 14 days | Team confirms that it can find its last incident |
| 5, 4 weeks | Old cluster read-only, then off | Retention has expired, or data is archived |

**Way back:** during parallel operation, agents write to both. A team can go back with one line of configuration.

**Ownership:** the platform team is responsible for availability up to the search. Each team is responsible for content, budget and schema. Security owns the audit rules. Each month every team sees its volume and cost, first as information. Real charging comes later, if at all.

## What changes if…

**Follow-up:** “It’s 14:00. Kafka lag is growing by 40 MB a second, there’s an incident in payments, and the buffer lasts for another ten hours. What do you do first?”

<details>
<summary>Worked answer</summary>

There are ten hours until loss, but the payments team is blind *now*. So the goal is to give payments fresh logs, not to reduce the lag as such.

1. **Payments first.** Because topics are separated by team, I start additional consumers for the payments topic with a separate group of workers. If they had to wait behind everybody else's backlog, they'd see 13:00 at best.
2. **Find the cause.** Has arrival risen, or has processing fallen? Compare bytes in per topic with bulk rejections and disk load in Elasticsearch.
3. **If one team is suddenly loud:** apply its limit. Its lines go to the archive only.
4. **If Elasticsearch is slow:** pause expensive work, such as moving indices between tiers or large reports. More Logstash would only increase the pressure.
5. **Watch the time:** at six hours remaining, extend Kafka's retention if there's disk space.
6. **Tell everyone:** “Logs are up to 40 minutes late. Payments is given priority. Metrics and traces are current. Next update at 14:30.” Otherwise 80 teams will look for faults that don't exist.

**Common mistake:** resetting the consumer group to the newest position to “get rid of the lag”. The graph looks good immediately, and the hours in between are missing from search, including the start of the payments incident. If it's truly necessary, note the old position and replay the gap later.

</details>

## Practice and references

**Exercise:** Management offers a choice: (a) double the Elasticsearch cluster, or (b) introduce Kafka and limits for the same money. Argue for one using the incident from the question. Then calculate: how much Kafka disk is needed for 72 hours at 8 TB a day, 5:1 compression and three copies?

<details>
<summary>Answer key</summary>

**(b).** A cluster twice the size would have survived this debug incident, but not one three times larger. The cause remains: any team can use the entire capacity, and there's no place for logs to wait. With (b), the same incident costs only one team its debug lines.

(a) is right if the cluster is already at its limit in *normal* operation. Then a buffer only delays the problem: with permanent overload, the lag never falls. So look at the load on a quiet day first.

**Kafka:** 8 TB ÷ 5 × 3 days × 3 copies = **14.4 TB**, plus free space, so about 19–20 TB. A good answer adds the question of whether 72 hours are necessary: they cover a long weekend without staff. If someone is on call, 24–48 hours are enough.

</details>

**References**

- Official: [Ingest reference architectures](https://www.elastic.co/docs/manage-data/ingest/ingest-reference-architectures) — Reading goal: compare the variants with and without Kafka.
- Official: [Kafka input for Logstash](https://www.elastic.co/docs/reference/logstash/plugins/plugins-inputs-kafka) — Reading goal: check consumer groups, threads and when positions are committed.
- Official: [Data tiers](https://www.elastic.co/docs/manage-data/lifecycle/data-tiers) — Reading goal: learn the purpose and hardware of each tier.
- Official: [Searchable snapshots](https://www.elastic.co/docs/deploy-manage/tools/snapshot-and-restore/searchable-snapshots) — Reading goal: check how the frozen tier reads from object storage, and the licence.
- Official: [Resilience in larger clusters](https://www.elastic.co/docs/deploy-manage/production-guidance/availability-and-resilience/resilience-in-larger-clusters) — Reading goal: distribute nodes and copies over three zones.
- Official: [Access control at document and field level](https://www.elastic.co/docs/deploy-manage/users-roles/cluster-or-deployment-auth/controlling-access-at-document-field-level) — Reading goal: see how to separate teams and hide fields.
- Study: [Logstash persistent queues](https://www.elastic.co/docs/reference/logstash/persistent-queues) — Reading goal: list what the queue protects against and what it doesn't.

**Related:** [P-060 the small version of this pipeline](../02-practitioner/P-060-centralized-logging-filebeat-logstash-elasticsearch.md) · [S-059 shards, copies and lifecycle](../03-senior/S-059-elasticsearch-shards-ilm-storage.md) · [L-059 the cost of observability](L-059-observability-cost-retention-ingestion.md) · [L-060 strategy across several clouds](L-060-multi-cloud-observability-strategy.md)
