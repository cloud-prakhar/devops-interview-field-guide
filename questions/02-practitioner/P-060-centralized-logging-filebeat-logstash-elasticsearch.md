# P-060 · Build a log pipeline that survives a restart and doesn’t leak emails

> “Twenty application servers write logs to local files. Developers log in with SSH to read them, stack traces are split into single lines when we copy them, and last month we found customer email addresses in a shared log. Design the central pipeline with Filebeat, Logstash, Elasticsearch and Kibana. What happens to a log line when a component is down?”

**ID:** P-060 · **Band:** Practitioner · **Technology:** Monitoring and Observability · **Style:** Architecture · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Architecture, Reliability, Security, Analytics · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **You follow the acknowledgement,** and can say where a line waits when each component is down.
- **Multi-line events are joined at the source,** in Filebeat, not later.
- **Personal data is removed before it's stored,** and preferably never logged.
- **Fields have fixed names and types.** You know what one service with a different type can cause.
- **Failures are visible:** parse errors, rejected documents, growing delay.
- **Access and retention** are part of the design.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“On each server, Filebeat reads the files and remembers its position. It joins stack traces into one event there, because only Filebeat sees the lines in their original order. It sends to two Logstash instances over TLS.

Logstash parses the text into fields, sets the event time from the line, replaces email addresses, and writes to a data stream in Elasticsearch. Three Elasticsearch nodes in different zones, with one replica, so that we can lose a node. Developers use Kibana with their normal login, and read-only access to their own services.

When something is down: if Logstash is down, Filebeat's position doesn't move, and the files are the buffer. If Elasticsearch is down, Logstash's persistent queue fills up on disk. When that's full, Logstash stops accepting, and the lines wait in the files again. So nothing is lost as long as the files are kept longer than the outage. I'd keep at least two or three days on the servers. Duplicates are possible, because delivery is at least once.

What's really lost are documents that Elasticsearch *rejects*, for example because a field has the wrong type. Trying again doesn't help there. So I'd switch on the dead letter queue in Logstash and set an alert on it.

For the emails: masking in Logstash is my safety net. The real fix is that the application doesn't log them.

I'd start with one service, compare the number of lines in the file with the number of documents, and only then roll out to all twenty servers.”

</details>

## How it works and why

**Assumptions:** 20 servers, about 10 GB of logs a day, 30 days searchable, TLS everywhere, one team that operates it. For this size you don't need Kafka.

**The flow and its buffers.** Blue is the source, amber is processing, green is storage, purple is access. The red box is the way out for documents that can never be stored. Without it, they disappear with only a line in Logstash's own log.

```mermaid
flowchart LR
  subgraph H["20 servers"]
    F["Log files<br/>kept 3 days"] -->|"new lines"| FB["Filebeat<br/>position + multiline"]
  end
  FB -->|"TLS, load balanced"| L1["Logstash A<br/>persistent queue on disk"]
  FB -->|"TLS"| L2["Logstash B<br/>persistent queue on disk"]
  L1 -->|"bulk requests, API key"| E[("Elasticsearch<br/>3 nodes, 3 zones, 1 replica")]
  L2 -->|"bulk requests"| E
  L1 -->|"rejected: 400 or 404"| D["Dead letter queue<br/>+ alert"]
  K["Kibana<br/>single sign-on, roles"] -->|"searches"| E
  DEV["Developers"] -->|"read only"| K
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef proc fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef view fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class F,FB src
  class L1,L2 proc
  class E store
  class K,DEV view
  class D bad
```

**Where does a line wait?**

| What's down | Where the lines wait | When they're lost |
| --- | --- | --- |
| Filebeat | In the file | The file is deleted before Filebeat is back |
| Both Logstash instances | In the file | The same |
| Elasticsearch | Logstash's queue, then the file | The same |
| One Logstash disk | — | What was only in that queue. A queue isn't replicated |
| Nothing, but the type is wrong | Dead letter queue, if enabled | Without that queue: immediately |

**The persistent queue** isn't on by default. Its default size is 1 GB. When it's full, Logstash slows down its inputs, and doesn't throw anything away. This is called *back pressure*.

**Why fixed fields?** Elasticsearch decides the type of a new field from the first document it sees. If service A sends `user: {"id": 42}` and service B sends `user: "ana"`, then B's documents are rejected. So agree on names. The Elastic Common Schema (ECS) offers ready-made ones, such as `service.name`, `log.level` and `trace.id`. Put application fields under their own prefix.

**When Logstash isn't necessary.** If all applications write JSON, Filebeat can send directly to Elasticsearch, and an ingest pipeline there can do light processing. It's one thing less to operate. I chose Logstash for the disk buffer, the masking and the text formats.

## Worked example

I ran Filebeat and Logstash 9.6.0 (`-oss` images) for real, with about 80 lines a second from two copies of a demo service. Logstash wrote to a file. The Elasticsearch output below follows the documentation, and I didn't run it.

**1. Filebeat,** with stack traces joined:

```yaml
filebeat.inputs:
  - type: filestream
    id: checkout                         # must be unique and must not change
    paths: ['/logs/checkout-*.log']
  - type: filestream
    id: billing-java
    paths: ['/logs/billing.log']
    parsers:
      - multiline:
          type: pattern
          pattern: '^\d{4}-\d{2}-\d{2}'  # a new event starts with a date
          negate: true                   # all other lines…
          match: after                   # …belong to the line before
output.logstash:
  hosts: ['logstash-a:5044', 'logstash-b:5044']
  loadbalance: true
  ssl.certificate_authorities: ['/etc/filebeat/ca.crt']
```

**2. Logstash:** parse, set the time, mask, convert:

```text
input { beats { port => 5044 } }        # add the ssl_* options in production
filter {
  grok {
    match => { "message" => "^%{TIMESTAMP_ISO8601:[@metadata][ts]} %{LOGLEVEL:[log][level]} %{NOTSPACE:[service][name]} %{GREEDYDATA:[@metadata][rest]}" }
  }
  kv { source => "[@metadata][rest]" target => "app" }
  mutate {
    rename  => { "[app][trace_id]" => "[trace][id]" "[app][version]" => "[service][version]" }
    convert => { "[app][status]" => "integer" "[app][duration_ms]" => "integer" }
    gsub    => [ "message",    "[\w.+-]+@[\w-]+\.[\w.]+", "<email>",
                 "[app][msg]", "[\w.+-]+@[\w-]+\.[\w.]+", "<email>" ]
    remove_field => [ "[event][original]" ]
  }
  date { match => [ "[@metadata][ts]", "ISO8601" ] }
}
output {
  elasticsearch {
    hosts => ["https://es-1:9200", "https://es-2:9200", "https://es-3:9200"]
    api_key => "${ES_API_KEY}"
    data_stream => true
    data_stream_dataset => "shop"
  }
}
```

`[event][original]` matters. Logstash can keep a copy of the original text there. If you mask only `message`, the email address is still in the copy.

**3. Settings** (`logstash.yml`):

```yaml
queue.type: persisted
queue.max_bytes: 4gb
dead_letter_queue.enable: true
```

**4. Results.**

The stack trace arrived as **one** event, with `log.flags: ["multiline"]`:

```text
2026-12-24T10:20:01.500Z ERROR billing version=3.1.0 route=/invoice status=500 duration_ms=903 msg="unhandled"
java.lang.IllegalStateException: no tax rate for region
	at com.shop.billing.Tax.rate(Tax.java:42)
	at com.shop.billing.Invoice.total(Invoice.java:88)
```

The email was masked: `msg="sent to <email>"`.

**5. The restart test.** I killed Logstash with `SIGKILL` while logs were being written, and started it again. At the end I compared the trace IDs in the files with those in the output:

```text
source lines 37678   delivered 37678   missing 0   duplicates 0
```

No duplicates this time, but don't count on that. If the confirmation is lost after the data was accepted, Filebeat sends the batch again. When duplicates matter, use a stable document ID, for example with Logstash's `fingerprint` filter.

**6. Watch these four values:**

| Signal | Means |
| --- | --- |
| Now minus the newest `@timestamp`, by service | Delay in the pipeline, or a silent service |
| Share of events with `_grokparsefailure` | A log format has changed |
| Size of the dead letter queue | Documents rejected because of field types |
| Free disk space on Elasticsearch nodes | At 95% used, indexes on that node become read-only |

## What changes if…

**Follow-up:** “After a release, Kibana shows no logs for one service. All the others are fine. The files on the server are growing. What happened?”

<details>
<summary>Worked answer</summary>

One service, right after a release: probably its log format changed. I'd check in this order:

1. **Wrong time.** If the date format changed, grok fails, and the event gets the time of processing. Then the logs *are* there, but without fields, so a filter on `service.name` hides them. I'd search for a word from the message without any filter, or for `tags : "_grokparsefailure"`.
2. **Rejected documents.** If a field changed its type, for example `status` from a number to `"OK"`, Elasticsearch answers with 400. That's in Logstash's log and in the dead letter queue.
3. **Not read at all.** Is the file name different, so that the path pattern doesn't match? Or was a new file smaller than 1,024 bytes? By default, `filestream` doesn't start reading before that. "The files are growing" makes this less likely.

To repair it: adapt the filter, and process the rejected events again from the dead letter queue. To prevent it: keep a few example lines for each service in Git, and run them through the filter in CI.

**Common mistake:** making the grok pattern more and more complicated so that it accepts every variation. Slow patterns cost CPU for each line. Ask the teams to log JSON instead: then a format change can't break the parser.

</details>

## Practice and references

**Exercise:** 20 servers write 10 GB a day in total. Elasticsearch fails on Friday at 18:00 and is repaired on Monday at 08:00. Two Logstash instances have a queue of 4 GB each. Are the logs safe if the servers keep files for one day? For three days? What will you see on Monday morning?

<details>
<summary>Answer key</summary>

- The outage lasts 62 hours, so 62 / 24 × 10 ≈ **26 GB**.
- The queues hold 8 GB, which is about 19 hours. Each event is stored with its metadata, which takes more room than the raw text, so in reality it’s less.
- The rest, about 18 GB, waits in the files. That's from Saturday around 13:00 at the latest.
- **One day of files:** the files from Saturday are deleted on Sunday, before they were read. **Data loss.**
- **Three days:** the oldest unread lines are about 43 hours old on Monday. **Safe.** Check that the disks have room for it.
- **On Monday:** a large wave. Logs arrive in Kibana with their *original* time, so the gap in the graph fills slowly, and current logs are late. Alerts based on logs may fire late or not at all.

A 62-hour outage of the logging cluster should trigger an alert on Friday at 18:05. That's worth more than a larger queue.

</details>

**References**

- Official: [Filebeat: how it works](https://www.elastic.co/docs/reference/beats/filebeat/how-filebeat-works) — Reading goal: read the section on “at least once” and its limits with file rotation.
- Official: [Manage multiline messages](https://www.elastic.co/docs/reference/beats/filebeat/multiline-examples) — Reading goal: understand `negate` and `match`.
- Official: [Logstash persistent queues](https://www.elastic.co/docs/reference/logstash/persistent-queues) — Reading goal: see the default size, back pressure, and what a queue doesn't protect against.
- Official: [Logstash dead letter queues](https://www.elastic.co/docs/reference/logstash/dead-letter-queues) — Reading goal: learn which responses end up there, and how to process them again.
- Official: [Elastic Common Schema](https://www.elastic.co/docs/reference/ecs) — Reading goal: find the standard names for five of your own fields.
- Study: [Kubernetes logging architecture](https://kubernetes.io/docs/concepts/cluster-administration/logging/) — Reading goal: compare the node agent and sidecar patterns if your servers are Kubernetes nodes.

**Related:** [F-060 follow one log line to Kibana](../01-foundations/F-060-elk-stack-log-processing-flow.md) · [S-059 shards, replicas and lifecycle](../03-senior/S-059-elasticsearch-shards-ilm-storage.md) · [L-058 a logging platform for terabytes a day](../04-lead/L-058-enterprise-logging-platform-terabytes-daily.md)
