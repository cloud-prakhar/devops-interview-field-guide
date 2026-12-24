# F-060 · Follow one log line from the server to Kibana

> “An application writes a line to a log file on server number seven. Ten seconds later a developer finds it in Kibana by searching for the order's status. Draw me everything that happened in between, and tell me what each part of the ELK Stack is for.”

**ID:** F-060 · **Band:** Foundations · **Technology:** Monitoring and Observability · **Style:** Architecture · **Roles:** DevOps, SRE · **Domains:** Architecture, Reliability, Analytics · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **Each part has one job:** Filebeat ships, Logstash parses, Elasticsearch stores and searches, Kibana shows.
- **You explain why we parse:** a text line becomes fields, so you can filter by `status` and not only search for words.
- **You mention the timestamp:** the time of the *event* isn't the time it arrived.
- **You know what happens when something is down.** Filebeat remembers its position and continues later.
- **You know it isn't always four parts.** Logstash is optional.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“ELK stands for Elasticsearch, Logstash and Kibana. In practice there's a fourth part at the beginning, usually Filebeat.

The application writes a line to a file. Filebeat, a small program on that server, watches the file, notices the new line and sends it on. It writes down how far it has read, so after a restart it continues from there.

It goes to Logstash. A pipeline there has three stages: input, filter, output. The filter is the interesting one. It takes the text and splits it into named fields, like level, route, status and duration. It also reads the time from the line, so that the event gets the time when it really happened. And it can remove things we don't want to store, like email addresses.

Logstash sends the result as a JSON document to Elasticsearch. That stores it in an index and prepares it for searching, a bit like the index at the end of a book: instead of reading all lines, it looks up which documents contain a value. It also keeps copies on other nodes.

Kibana is the web page. The developer types `app.status : 503`, Kibana sends the search to Elasticsearch, and shows the results over time.

And if the developer finds nothing, I'd follow the same path from the left: is it in the file, did Filebeat send it, could Logstash parse it, is it in the index, and is Kibana showing the right time range?”

</details>

## How it works and why

**What each part does:**

| Part | Runs where | Job | If it stops |
| --- | --- | --- | --- |
| Filebeat | On every server | Reads files and forwards new lines | New lines wait in the file |
| Logstash | Central | Parses, enriches, removes, routes | Filebeat waits and tries again |
| Elasticsearch | A cluster of nodes | Stores documents and searches them | Logstash waits. No searching |
| Kibana | Central | Search page and dashboards | Collection continues. Nobody sees it |

**Why collect logs centrally at all?** With 50 servers, nobody can log in to each one and run `grep`. And when a server or container disappears, its files disappear too, often just when you need them.

**The complete flow.** Blue is where the line is created and shipped, amber is where it changes, green is storage, and purple is where people see it. The dotted arrow is the confirmation. Filebeat moves its bookmark forward only once the next stage has accepted the lines.

```mermaid
flowchart LR
  APP["Application"] -->|"1. writes a line"| F["checkout.log<br/>on server 7"]
  F -->|"2. reads new lines"| FB["Filebeat<br/>remembers its position"]
  FB -->|"3. sends batches, port 5044"| LS["Logstash<br/>input, filter, output"]
  LS -.->|"confirms"| FB
  LS -->|"4. JSON documents"| ES[("Elasticsearch<br/>index with copies")]
  U["Developer"] -->|"5. app.status : 503"| K["Kibana"]
  K -->|"6. search request"| ES
  ES -->|"7. matching documents"| K
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef proc fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef view fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class APP,F,FB src
  class LS proc
  class ES store
  class K,U view
```

**Why parse?** In plain text, a search for `503` also finds an order with the number 1503, or a duration of 503 ms. With fields, `status : 503` means exactly that. You can also calculate, for example the average of `duration_ms`. That only works if it's stored as a number.

**Words you'll hear:**

- **Document:** one event, stored as JSON.
- **Index:** a collection of documents. For logs you normally use a **data stream**, one name with several indexes behind it.
- **Shard:** a part of an index. A **replica** is a copy of a shard, on another node.
- **Grok:** a Logstash filter that describes text with named patterns, such as `TIMESTAMP_ISO8601`.

**A simpler design.** If your application already writes JSON, there's little left to parse. Filebeat can send directly to Elasticsearch. Elastic also offers one agent for logs and metrics, Elastic Agent, and Elasticsearch has its own *ingest pipelines* for parsing. Start simple. Add Logstash when you need heavier processing, several outputs or a buffer.

## Worked example

I ran the first half for real: Filebeat and Logstash 9.6.0 (the open-source `-oss` images), with Logstash writing the finished documents to a file. The Elasticsearch and Kibana steps are taken from the documentation, and I didn't run them.

**1. The line in the file:**

```text
2026-12-24T10:19:33.536Z INFO checkout version=1.8.0 trace_id=eefc34ceaeafc0cd route=/products status=200 duration_ms=30 msg="ok"
```

**2. Filebeat** (`filebeat.yml`):

```yaml
filebeat.inputs:
  - type: filestream
    id: checkout                      # a unique ID for each input
    paths: ['/logs/checkout-*.log']
output.logstash:
  hosts: ['logstash:5044']
```

**3. Logstash** (`logstash.conf`): first the beginning of the line, then the `key=value` pairs, then the time:

```text
input  { beats { port => 5044 } }
filter {
  grok {
    match => { "message" => "^%{TIMESTAMP_ISO8601:[@metadata][ts]} %{LOGLEVEL:[log][level]} %{NOTSPACE:[service][name]} %{GREEDYDATA:[@metadata][rest]}" }
  }
  kv     { source => "[@metadata][rest]" target => "app" }
  mutate { convert => { "[app][status]" => "integer" "[app][duration_ms]" => "integer" } }
  date   { match => [ "[@metadata][ts]", "ISO8601" ] }
}
output { elasticsearch { hosts => ["https://elasticsearch:9200"] data_stream => true } }
```

A real cluster also needs a login and a certificate here.

**4. The resulting document** (real output, shortened):

```json
{
  "@timestamp": "2026-12-24T10:19:33.536Z",
  "log": {"level": "INFO", "file": {"path": "/logs/checkout-b.log"}, "offset": 0},
  "service": {"name": "checkout"},
  "app": {"route": "/products", "status": 200, "duration_ms": 30, "msg": "ok"}
}
```

`status` is a number without quotation marks, so you can compare it. `offset` is the position in the file.

**5. Searches in Kibana's Discover page,** in the Kibana Query Language (KQL):

```text
app.status : 503
service.name : "checkout" and app.duration_ms > 1000
log.level : "ERROR" and not app.route : "/health"
```

**When a line doesn't fit the pattern.** I added a broken line on purpose. Logstash didn't drop it. It passed it on with a warning tag:

```json
{"@timestamp": "2026-12-24T10:23:38.819Z", "tags": ["_grokparsefailure"],
 "message": "2026-12-24 WARN??? half-written line without the usual fields"}
```

Look at the time. The date couldn't be read, so the event got the time of *processing*, minutes later. A search around the original time won't show it. So search for `tags : "_grokparsefailure"` regularly.

## What changes if…

**Follow-up:** “Logstash is down for ten minutes. Do we lose the logs from those ten minutes?”

<details>
<summary>Worked answer</summary>

Normally not. Filebeat keeps trying, and its bookmark stays where the last confirmed line was. When Logstash is back, it continues from there, and the logs arrive late. I tried it by killing Logstash while 80 lines a second were being written. In the end, all 37,678 lines had arrived.

You *can* lose lines if a log file is rotated and **deleted** before Filebeat has read it. So keep rotated files longer than the longest outage you expect. In containers, the file may also disappear together with the container.

And duplicates are possible. Filebeat promises “at least once”: if a confirmation gets lost, it sends the lines again.

**Common mistake:** looking in Kibana, seeing nothing, and concluding that the application didn't log anything. Check the time range first, then follow the path from the file onwards.

</details>

## Practice and references

**Exercise:** A developer says “my log line isn't in Kibana”. Write down five checks in order, from the source to the screen, and what each one proves.

<details>
<summary>Answer key</summary>

1. **Is it in the file?** `grep` on the server. If not, it's the application or its log level.
2. **Has Filebeat read it?** Look at its own log for errors, and check that the path matches. A trap with new, small files: by default, the `filestream` input waits until a file is larger than 1,024 bytes.
3. **Did Logstash accept and parse it?** Look for errors, and for events tagged `_grokparsefailure`.
4. **Is it in Elasticsearch?** Search for a unique value, such as the trace ID, over a wide time range. If it's there, only the time or a field is wrong.
5. **Is Kibana looking in the right place?** Time range, time zone, data view, and forgotten filters.

If you're in a hurry, do step 5 first, because it takes five seconds and is often the answer.

</details>

**References**

- Official: [The Elastic Stack](https://www.elastic.co/docs/get-started/the-stack) — Reading goal: see how the components fit together, and which are optional.
- Official: [How Filebeat works](https://www.elastic.co/docs/reference/beats/filebeat/how-filebeat-works) — Reading goal: understand the registry and “at least once” delivery.
- Official: [Grok filter plugin](https://www.elastic.co/docs/reference/logstash/plugins/plugins-filters-grok) — Reading goal: read a pattern, and see what happens when it doesn't match.
- Official: [Data streams](https://www.elastic.co/docs/manage-data/data-store/data-streams) — Reading goal: learn why logs use one name with several indexes behind it.
- Study: [Kibana Query Language](https://www.elastic.co/docs/explore-analyze/query-filter/languages/kql) — Reading goal: write the three searches above without looking.

**Related:** [F-056 metrics, logs and traces](F-056-monitoring-versus-observability-metrics-logs-traces.md) · [P-060 build a centralized logging pipeline](../02-practitioner/P-060-centralized-logging-filebeat-logstash-elasticsearch.md) · [F-030 count errors in an access log with Python](F-030-python-parse-an-access-log-for-errors-per-path.md)
