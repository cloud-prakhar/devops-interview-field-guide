# F-059 · Someone deleted Grafana. Did we lose our metrics?

> “A colleague cleaned up a server and deleted the Grafana container. They're worried that they've destroyed a year of monitoring data. Have they? Explain what Grafana actually stores, what it doesn't, and how you'd set it up so this wouldn't matter.”

**ID:** F-059 · **Band:** Foundations · **Technology:** Monitoring and Observability · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **Grafana displays data. It normally doesn't store it.** The metrics live in the data source, such as Prometheus.
- **You know what Grafana does store:** dashboards, users, data source settings and alert rules, in its own database.
- **You can explain the path of one panel:** browser, Grafana, data source, and back.
- **You check before you promise:** did Prometheus use the same disk, and is there a volume?
- **You'd keep dashboards as files in Git,** so that Grafana can be rebuilt.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Probably not. Grafana is the screen, not the archive. When I open a dashboard, each panel sends a query to a data source, for example Prometheus, and Grafana draws the answer. The year of metrics is in Prometheus. If that's still running, nothing is lost there. While Grafana was gone, Prometheus went on collecting.

What may be lost is what Grafana keeps itself: dashboards, users, folders, the data source settings and Grafana's alert rules. By default they're in a small SQLite database file, in its data directory. If that directory was on a volume, we start a new container with the same volume and everything is back. If it was only inside the container, then dashboards that people made by clicking are gone.

I'd check three things. Is Prometheus up, and does it have old data? Is there a leftover Grafana volume or a backup? And did we have any alerts defined in Grafana? Because those weren't being evaluated in the meantime, and that's more urgent than the graphs.

To make it harmless next time, I'd use provisioning: the data sources and dashboards are files in Git, and Grafana loads them when it starts. Then a new Grafana is ready after a minute. For anything still made by hand, I'd use a volume with backups, or an external PostgreSQL or MySQL database.”

</details>

## How it works and why

**The parts of Grafana:**

- **Data source:** a connection to a system that holds data, such as Prometheus, Elasticsearch or a cloud monitoring service. It has an address, a type and credentials.
- **Dashboard:** a page of panels. It's stored as a JSON document.
- **Panel:** one graph, number or table. It has a query in the language of its data source: PromQL for Prometheus.
- **Variable:** a drop-down at the top, such as `$instance`, so that one dashboard serves many servers.
- **Grafana's database:** users, permissions, dashboards and settings. The default is SQLite. The documentation recommends MySQL or PostgreSQL for production.

**What happens when you open a dashboard.** The two coloured boxes separate what Grafana owns (blue) from what Prometheus owns (green). The metric data only passes through Grafana.

```mermaid
sequenceDiagram
  participant U as Your browser
  box rgb(219,234,254) Grafana
    participant G as Grafana server
    participant D as Grafana database
  end
  box rgb(220,252,231) Data source
    participant P as Prometheus
  end
  U->>G: Open dashboard "Checkout service"
  G->>D: Load the dashboard JSON
  D-->>G: Panels, queries, data source ID
  G-->>U: Page layout
  U->>G: Run the panel's query for the last 15 minutes
  G->>P: PromQL range query with start, end and step
  P-->>G: Time stamps and values
  G-->>U: Data to draw
```

Your browser doesn't talk to Prometheus directly. The Grafana *server* does. So the address in the data source must work **from the Grafana server**. In a container, `http://localhost:9090` means the Grafana container itself. That's one of the most common beginner problems.

**What's lost with each part:**

| You lose | Metrics history | Dashboards | Collection continues? |
| --- | --- | --- | --- |
| The Grafana container, data on a volume | Kept | Kept | Yes |
| The Grafana container, no volume | Kept | Lost, unless they're in Git | Yes |
| The Prometheus container, no volume | **Lost** | Kept, but empty | No |

**Provisioning.** At start-up, Grafana reads YAML files that describe data sources and point to a folder of dashboard files. Changes to a provisioned dashboard can't be saved in the web page by default. You change the file, in Git, and everybody sees who changed what.

## Worked example

Real run with Grafana 13.4.1 and Prometheus 3.17.0.

**1. Describe the data source and the dashboards in files.**

```yaml
# provisioning/datasources/prometheus.yml
apiVersion: 1
datasources:
  - name: Prometheus
    uid: prom                       # dashboards refer to this ID, so keep it stable
    type: prometheus
    access: proxy                   # the Grafana server sends the queries
    url: http://prometheus:9090     # as seen from Grafana, not from your browser
    isDefault: true
    editable: false
```

```yaml
# provisioning/dashboards/files.yml
apiVersion: 1
providers:
  - name: git
    type: file
    allowUiUpdates: false
    options:
      path: /var/lib/grafana/dashboards
```

**2. One panel** from the dashboard file, shortened:

```json
{
  "type": "timeseries",
  "title": "Requests per second by status",
  "datasource": {"type": "prometheus", "uid": "prom"},
  "targets": [{
    "expr": "sum by (status) (rate(http_requests_total{job=\"checkout\"}[$__rate_interval]))",
    "legendFormat": "{{status}}"
  }]
}
```

`$__rate_interval` is filled in by Grafana. It chooses a range that contains at least four scrapes, so the graph doesn't break when you zoom.

**3. Prove it by deleting Grafana.** I made a second dashboard by hand in the web interface, then removed the container and started a new one with the same files and no volume:

```text
before:  ['Checkout service', 'Made in the UI']
after:   ['Checkout service']
```

The dashboard from the file came back. The handmade one was gone. And the first graph immediately showed data from *before* the deletion, because Prometheus had kept it.

**4. Check the connection** without opening a browser. The password is a lab value:

```text
$ curl -s http://admin:lab-only@localhost:19300/api/datasources/uid/prom/health
{"message":"Successfully queried the Prometheus API.","status":"OK", …}
```

## What changes if…

**Follow-up:** “The new Grafana is running, but every panel says ‘No data’. Prometheus is fine. What do you check?”

<details>
<summary>Worked answer</summary>

I'd go along the path of one panel:

1. **Time range.** Is the dashboard set to a period that has data?
2. **Data source.** Does its test succeed? If not: is the address right *from the Grafana server*?
3. **Which data source does the panel use?** Panels refer to it by its ID. If the new one got a different ID, imported dashboards point to something that doesn't exist. That's why I fix `uid` in the file.
4. **The query.** I copy it into Explore, or into Prometheus itself, and remove the label filters one at a time. If the drop-down variables are empty, a filter like `instance="$instance"` matches nothing.

The panel's *Inspect* view shows the exact query that was sent, and the answer.

**Common mistake:** repairing dashboards by hand in the web interface during the incident, and forgetting to put the change into Git. The next restart brings back the old version. With `allowUiUpdates: false`, Grafana refuses to save, and reminds you.

</details>

## Practice and references

**Exercise:** Your team has one Grafana container without a volume, and 12 dashboards that were all made by hand. You have an hour. Write down the steps to make it safe, in order, without losing a dashboard.

<details>
<summary>Answer key</summary>

1. **Don't restart or recreate the container.** The dashboards exist only inside it.
2. **Copy the data out first:** `docker cp grafana:/var/lib/grafana ./grafana-backup`. For a clean SQLite copy, do it while Grafana is stopped (`docker stop`, not `docker rm`).
3. **Export the dashboards** as JSON, from the interface or the HTTP API, and commit them to Git. Look for passwords in them first.
4. **Write the provisioning files** for the data source and the dashboard folder. Use the same data source ID that the panels already contain.
5. **Test with a second Grafana** on another port. Compare all 12 dashboards.
6. **Replace the old one,** this time with a named volume too.

Step 2 before step 3 is the important part: get a copy before you change anything. To be sure at the end, delete the new container on purpose and start it again.

</details>

**References**

- Official: [Dashboards overview](https://grafana.com/docs/grafana/latest/fundamentals/dashboards-overview/) — Reading goal: follow the data from the source, through the query, to the panel.
- Official: [Provision Grafana](https://grafana.com/docs/grafana/latest/administration/provisioning/) — Reading goal: learn both file types and what `allowUiUpdates` does.
- Official: [Configure Grafana: database](https://grafana.com/docs/grafana/latest/setup-grafana/configure-grafana/) — Reading goal: find what the database contains and the warning about SQLite in production.
- Study: [Template variables for Prometheus](https://grafana.com/docs/grafana/latest/datasources/prometheus/template-variables/) — Reading goal: understand `$__rate_interval`, and build a drop-down for `instance`.

**Related:** [F-055 a recreated container lost its data](F-055-docker-volumes-bind-mounts-lost-database.md) · [F-057 how Prometheus collects metrics](F-057-prometheus-architecture-exporters-scraping.md) · [S-057 missing metrics and “No data”](../03-senior/S-057-missing-metrics-failed-scrapes-no-data.md)
