# P-057 · Every dashboard was green, and nobody could open the shop

> “On Sunday morning the shop was unreachable for two hours. All our dashboards were green: pods running, CPU normal, no errors in the metrics. A customer told us. It turned out that a certificate had expired. Why didn’t our monitoring see it, and what do you build so that this can’t happen again?”

**ID:** P-057 · **Band:** Practitioner · **Technology:** Monitoring and Observability · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Networking, Security · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **You explain the blind spot:** requests that never reach the application don't appear in its metrics.
- **You add a check from outside,** along the same path that users take.
- **You understand `up` against `probe_success`.** This is the classic Blackbox Exporter mistake.
- **A status code of 200 isn't enough.** You check the content.
- **You alert weeks before a certificate expires,** and also check that renewal really works.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Our metrics come from inside the application. With an expired certificate, the browser stops during the TLS handshake, before any request is sent. The application saw nothing: no errors, just less traffic. So the dashboards were telling the truth, but answering the wrong question.

First, restore service: renew the certificate, load it in the load balancer, and verify it from outside, with `curl` or `openssl s_client`.

Then I'd add a check that behaves like a user. The Blackbox Exporter does that. Prometheus asks it to open a URL, and it does the DNS lookup, connection, TLS handshake and HTTP request, and reports success, how long each part took, the status code, and when the certificate expires.

There's one trap. The metric `up` for that job only says that Prometheus reached the *exporter*. It stays 1 even if the website is down. The alert has to use `probe_success`.

I'd have three alerts. The probe fails for two or three minutes: page someone. The certificate expires in less than 21 days: a ticket. And no probe results at all, because missing data also looks green.

I'd check a page that proves something, such as a health page that contains a certain text, because a maintenance page can also return 200. And the probe has to run from outside our own network. Otherwise it doesn't use the same DNS, firewall and load balancer as the customer.

And one more signal we already had: traffic fell to nearly zero on a Sunday morning. That deserves an alert too.”

</details>

## How it works and why

**Two points of view.** *White-box* monitoring uses what the system says about itself. *Black-box* monitoring tests the visible behaviour from the outside, like a user. White-box shows causes and early signs. Black-box finds everything between the user and your code: DNS, certificates, load balancers, firewalls.

**Where the request stopped.** In the diagram, the red path is Sunday's customer. The application's metrics begin only at the green box, after the point of failure. The amber path is the new check, which takes the same way as the customer.

```mermaid
flowchart LR
  U["Customer"] -->|"1. DNS"| D["DNS"]
  U -->|"2. TLS handshake fails:<br/>certificate expired"| LB["Load balancer<br/>certificate"]
  LB -->|"never reached"| A["Application<br/>/metrics: no errors"]
  P["Prometheus"] -->|"scrapes: all green"| A
  P -->|"GET /probe?target=https://shop…"| B["Blackbox Exporter<br/>outside our network"]
  B -->|"same path as the customer"| LB
  B -->|"probe_success 0"| P
  classDef user fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef app fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef probe fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef core fill:#dbeafe,stroke:#2563eb,color:#172554
  class U,LB user
  class A app
  class B probe
  class P,D core
```

**How a multi-target exporter works.** Node Exporter describes its own machine. The Blackbox Exporter describes *other* addresses, given as a parameter:

```text
http://blackbox:9115/probe?module=http_2xx&target=https://shop.example.com/
```

Prometheus normally connects to the addresses in its target list. Here that would be the website, which has no `/probe`. So relabelling changes three things before the scrape:

1. the website address becomes the URL parameter `target`;
2. the same address becomes the label `instance`, so that you can see which site it is;
3. the connection itself goes to the exporter.

**`up` or `probe_success`:**

| | `up` | `probe_success` |
| --- | --- | --- |
| Question | Did Prometheus reach the exporter? | Could the exporter open the website? |
| Website down | **1** | 0 |
| Exporter down | 0 | No value at all |

**What a probe doesn't show.** One successful request every 30 seconds says nothing about 5% of requests failing, or only for some customers. You need both points of view.

## Worked example

Real run with Blackbox Exporter 0.30.0 and Prometheus 3.17.0. The test server had one certificate that was valid for ten more days, and one that expired on 1 December 2026.

**1. Modules** define what “success” means (`blackbox.yml`):

```yaml
modules:
  http_2xx:
    prober: http
    timeout: 5s
  http_health_body:
    prober: http
    timeout: 5s
    http:
      fail_if_body_not_matches_regexp: ['"status":"ok"']
```

**2. Prometheus job:**

```yaml
- job_name: blackbox
  metrics_path: /probe
  params: {module: [http_health_body]}
  static_configs:
    - targets: ['https://shop.example.com/healthz']
  relabel_configs:
    - source_labels: [__address__]
      target_label: __param_target
    - source_labels: [__param_target]
      target_label: instance
    - target_label: __address__
      replacement: blackbox:9115        # the exporter's real address
```

**3. What the lab showed:**

| Target | Module | `up` | `probe_success` | Status code |
| --- | --- | ---: | ---: | ---: |
| Healthy page | `http_2xx` | 1 | 1 | 200 |
| Expired certificate | `http_2xx` | **1** | **0** | 0 |
| Port closed | `http_2xx` | **1** | **0** | 0 |
| Page doesn't exist | `http_2xx` | 1 | 0 | 404 |
| Maintenance page | `http_2xx` | 1 | **1** | 200 |
| Maintenance page | `http_health_body` | 1 | 0 | 200 |

`up` was 1 in every row. And only the check of the content found the maintenance page. A status code of 0 means that no HTTP answer arrived, so the problem is earlier: DNS, connection or TLS.

**4. Ask the exporter for the reason,** by adding `&debug=true` to the probe URL:

```text
level=ERROR msg="Error for HTTP request" … err="Get \"https://172.18.0.5:8444/\": tls: failed to verify certificate:
x509: certificate has expired or is not yet valid: current time 2026-12-24T10:16:09Z is after 2026-12-01T00:00:00Z"
```

**5. Days until expiry,** for the certificate that was still valid:

```text
(probe_ssl_earliest_cert_expiry - time()) / 86400
{instance="https://shop.lab:8443/"}  9.99
```

The expired one gave **no value** for this metric, because the handshake failed. So an expiry alert alone isn't enough. After the date has passed, only `probe_success` finds it.

**6. Alerts:**

```yaml
groups:
  - name: availability
    rules:
      - alert: SiteUnreachable
        expr: probe_success{job="blackbox"} == 0
        for: 2m
        labels: {severity: critical}
        annotations: {summary: "{{ $labels.instance }} fails its outside check"}
      - alert: CertificateExpiresSoon
        expr: probe_ssl_earliest_cert_expiry - time() < 21 * 86400
        for: 1h
        labels: {severity: warning}
      - alert: ProbeResultsMissing
        expr: absent(probe_success{job="blackbox"})
        for: 5m
        labels: {severity: critical}
```

**Verify after the repair** from outside your network:

```bash
echo | openssl s_client -connect shop.example.com:443 -servername shop.example.com 2>/dev/null \
  | openssl x509 -noout -dates -subject
```

## What changes if…

**Follow-up:** “Our certificates renew automatically every 60 days. Do we still need the expiry alert?”

<details>
<summary>Worked answer</summary>

Yes. The alert checks that the automation works. Two typical failures:

- **Renewal fails silently,** for example because a DNS permission was changed.
- **Renewal works, but the server still uses the old file.** The new certificate is on the disk, and nobody reloaded the web server. A check of the *file* would be green. The probe looks at what's really delivered.

I'd set the threshold from the renewal schedule. If a 90-day certificate is renewed 30 days before its end, it should never have fewer than 30 days left. An alert at 21 days leaves more than a week for a retry and still three weeks to repair it. If your certificates have shorter lifetimes, choose a fraction, for example a quarter of the lifetime.

**Common mistake:** setting `insecure_skip_verify: true` in the probe because an internal certificate isn't trusted. The probe then stops testing the very thing that broke on Sunday. Give the exporter the internal certificate authority with `ca_file` instead.

</details>

## Practice and references

**Exercise:** You get this at 02:00. What's the most likely area of the fault, and what's your next command?

1. `probe_success` 0, status code 503, and the application's own error rate is zero.
2. `probe_success` 0 for *all* 30 sites at the same second. `up` is 1.
3. `probe_success` 1, but `probe_duration_seconds` rose from 0.2 to 4 seconds.

<details>
<summary>Answer key</summary>

1. **The load balancer or proxy answers 503 itself**, because it has no healthy backend. The application never saw the request. Look at the health of the targets in the load balancer.
2. **The probe's own location** is the suspect: its network, DNS or outgoing firewall. Thirty sites rarely fail in the same second. Run the `curl` from another place. To avoid this at night, probe from at least two locations and page only if both fail.
3. **Slow, but reachable.** Look at `probe_http_duration_seconds`, which has a `phase` label: `resolve`, `connect`, `tls`, `processing` and `transfer`. High `processing` means the server is slow to answer, and high `resolve` means DNS.

In all three, the probe tells you *where* to continue, not the cause.

</details>

**References**

- Official: [Understanding the multi-target exporter pattern](https://prometheus.io/docs/guides/multi-target-exporter/) — Reading goal: follow the three relabelling steps until you can explain them.
- Official: [Blackbox Exporter](https://github.com/prometheus/blackbox_exporter) — Reading goal: see the supported probe types and how `debug=true` works.
- Official: [Alerting practices](https://prometheus.io/docs/practices/alerting/) — Reading goal: read why alerts should follow what users notice, and the section on metamonitoring.
- Study: [Monitoring distributed systems: black-box versus white-box](https://sre.google/sre-book/monitoring-distributed-systems/) — Reading goal: explain when each point of view finds a problem first.

**Related:** [P-020 TLS certificate chain and name errors](P-020-debug-tls-with-openssl-s-client.md) · [P-038 ingress returns 502, 503 or 504](P-038-kubernetes-ingress-502-503-504.md) · [P-059 alert routing with Alertmanager](P-059-alertmanager-routing-alert-storm.md)
