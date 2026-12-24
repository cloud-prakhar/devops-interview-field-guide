# S-056 · Design monitoring for a Kubernetes cluster shared by twelve teams

> “We run one production cluster: 80 nodes, about 3,000 pods, twelve product teams. Today everybody installs their own Prometheus. Design one monitoring setup with Prometheus and Grafana. Where do the metrics come from, how does a team add its service without asking you, and what happens to monitoring when a node or the cluster itself has a problem?”

**ID:** S-056 · **Band:** Senior · **Technology:** Monitoring and Observability · **Style:** Architecture · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Architecture, Reliability, Security, Performance · **Also:** Kubernetes · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **You know the four sources,** and which question each one answers: the kubelet's cAdvisor, kube-state-metrics, Node Exporter, and the applications.
- **Metrics Server isn't a monitoring system.** It feeds autoscaling.
- **Self-service with limits:** `ServiceMonitor` and `PrometheusRule` in the team's namespace, and a sample limit that protects everyone else.
- **You size it with numbers,** and say when one Prometheus isn't enough.
- **Two replicas, spread over zones,** and something outside the cluster that notices if all of it is gone.
- **You name the silent failure:** a label that isn't selected gives no targets and no error.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run one platform-owned stack with the Prometheus Operator, two identical Prometheus replicas in different zones, two or three Alertmanagers, and Grafana with its settings in Git.

Four sources. cAdvisor, built into the kubelet, tells me what containers really use. kube-state-metrics tells me what Kubernetes *thinks*: desired replicas, restarts, pending pods, limits. Node Exporter tells me about the machines. And the applications tell me about users: requests, errors, latency. I need the first two together, for example usage divided by limit.

Self-service: a team adds a ServiceMonitor and its alert rules next to its Deployment, in its own repository. The operator turns that into Prometheus configuration. An admission policy checks for a team label and an owner. Each scrape gets a sample limit, so one bad label can't bring down monitoring for twelve teams.

Size: I'd estimate the number of active series. Say 3,000 pods at 400 series each, plus the cluster parts: about 1.5 million. That's realistic for one well-equipped Prometheus. At 30 seconds, it's 50,000 samples a second and about 255 GB for 30 days on each replica. If it grows to three or four times that, I'd split by function, and use Thanos or Mimir for the overall view.

Failures: if a node dies, the second replica continues, and Alertmanager removes the duplicate alerts. If the whole cluster is down, everything inside is down too. So there's a heartbeat to an external service and a probe from outside.

The migration: run it next to the old ones, move two teams, compare the alerts for two weeks, then switch off the old instances one by one.”

</details>

## How it works and why

**Assumptions:** self-managed Prometheus, 30 days of local data, one cluster. A managed Prometheus service would remove storage and availability from your list. The questions of labels, limits and self-service remain.

**The four sources:**

| Source | Runs as | Answers | Example |
| --- | --- | --- | --- |
| cAdvisor, in the kubelet | On every node already | What does the container use? | `container_memory_working_set_bytes` |
| kube-state-metrics | One Deployment | What's the state of the objects? | `kube_deployment_status_replicas_available` |
| Node Exporter | DaemonSet | How is the machine? | `node_filesystem_avail_bytes` |
| Application | In the pod | How are the users? | `http_requests_total` |

Metrics Server is a separate thing. It delivers current CPU and memory values for the HorizontalPodAutoscaler and `kubectl top`. It has no history.

**From a team's repository to a scrape.** Purple belongs to the teams, blue to the platform, green are the sources, and red is outside the cluster.

```mermaid
flowchart TB
  subgraph TEAM["Team namespace: shop"]
    SM["ServiceMonitor<br/>PrometheusRule"]
    APP["checkout pods<br/>/metrics"]
  end
  subgraph MON["Namespace: monitoring"]
    OP["Prometheus Operator"]
    P1["Prometheus 0<br/>zone a"]
    P2["Prometheus 1<br/>zone b"]
    AM["Alertmanager x3"]
    G["Grafana"]
  end
  subgraph SRC["Cluster sources"]
    K["kubelet / cAdvisor<br/>80 nodes"]
    KSM["kube-state-metrics"]
    NE["Node Exporter<br/>DaemonSet"]
  end
  SM -->|"selected by label"| OP
  OP -->|"writes config, reloads"| P1
  OP -->|"same config"| P2
  P1 -->|"scrape"| APP
  P1 -->|"scrape"| K
  P1 -->|"scrape"| KSM
  P1 -->|"scrape"| NE
  P2 -->|"scrapes the same targets"| APP
  P1 -->|"alerts"| AM
  P2 -->|"same alerts"| AM
  G -->|"PromQL"| P1
  AM -->|"heartbeat"| EXT["External watchdog<br/>and outside probes"]
  classDef team fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef plat fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef src fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ext fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class SM,APP team
  class OP,P1,P2,AM,G plat
  class K,KSM,NE src
  class EXT ext
```

**Two replicas aren't a cluster.** Each one scrapes everything and stores its own copy. They don't exchange data. If replica 0 restarts, it has a gap that replica 1 doesn't have. A load balancer in front of both would show graphs that jump. So Grafana uses one of them, or a Thanos Querier that merges both ([L-056](../04-lead/L-056-multi-cluster-monitoring-thanos-mimir.md)). For alerts, two replicas work immediately, because Alertmanager removes duplicates.

**Estimating the size:**

- **Series:** 3,000 pods × 400 + 80 nodes × 1,000 + about 200,000 for the state of Kubernetes objects ≈ 1.48 million.
- **Samples per second:** 1.48 million / 30 s ≈ 49,000.
- **Disk for 30 days:** 49,000 × 2,592,000 s × 2 bytes ≈ 255 GB for each replica. The documentation gives 1–2 bytes per sample. Plan at least 30% extra.
- **Memory:** in my lab ([S-058](S-058-prometheus-cardinality-recording-rules-performance.md)), 200,000 simple series took about 510 MB more, or roughly 2.7 KB each. For 1.48 million, that's nearly 4 GB before any queries, and rolling deployments create additional short-lived series. I'd start with a request of 12 GB and measure `process_resident_memory_bytes`.

**Protection between teams:**

- `sampleLimit` in each ServiceMonitor, and `enforcedSampleLimit` in the Prometheus resource as an upper bound that teams can't change.
- `enforcedNamespaceLabel`, so that a team's metrics and rules are bound to its own namespace.
- Role-based access: teams may create `ServiceMonitor` and `PrometheusRule` only in their namespace.
- Prometheus itself has only read access to what it needs for discovery. Its web interface isn't public: everyone who reaches it can read all metrics.

**An alternative: one Prometheus for each team.** It isolates teams well, but cluster metrics are scraped twelve times, and twelve teams operate storage and upgrades. It makes sense if teams need strict separation.

## Worked example

I ran the self-service part on a single-node k3s 1.37.4 with Prometheus Operator 0.96.0.

**1. The platform's Prometheus** selects ServiceMonitors in all namespaces that carry a certain label:

```yaml
apiVersion: monitoring.coreos.com/v1
kind: Prometheus
metadata: {name: main, namespace: monitoring}
spec:
  replicas: 2
  retention: 30d
  serviceAccountName: prometheus
  serviceMonitorSelector: {matchLabels: {release: main}}
  serviceMonitorNamespaceSelector: {}        # {} = all namespaces
  enforcedSampleLimit: 50000
  topologySpreadConstraints:
    - maxSkew: 1
      topologyKey: topology.kubernetes.io/zone
      whenUnsatisfiable: DoNotSchedule
      labelSelector: {matchLabels: {prometheus: main}}
  storage:
    volumeClaimTemplate:
      spec:
        accessModes: [ReadWriteOnce]
        resources: {requests: {storage: 350Gi}}
```

**2. The team's part:**

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: checkout
  namespace: shop
  labels: {release: main}                    # without this, nothing happens
spec:
  selector: {matchLabels: {app: checkout}}   # labels of the Service, not of the pods
  endpoints:
    - port: http-metrics                     # the NAME of the Service port
      interval: 30s
```

**3. The silent failure, reproduced.** First I created the ServiceMonitor *without* the label, then I added it:

```text
active targets 0 []
$ kubectl -n shop label servicemonitor checkout release=main
servicemonitor.monitoring.coreos.com/checkout labeled
active targets 2 [('checkout', 'up'), ('checkout', 'up')]
```

`kubectl apply` had reported success before. There was no event and no failed target, just nothing. The two pods appeared about ten seconds after the label was added. Three names must match: the label on the ServiceMonitor, the label on the *Service*, and the port's *name*.

So don't leave this to memory. Let an admission policy reject a ServiceMonitor without the label, or select all of them and check ownership in another way.

**4. The first alerts for everyone,** delivered by the platform:

```promql
# Desired replicas aren't available
kube_deployment_spec_replicas - kube_deployment_status_replicas_available > 0
# Containers restart repeatedly
increase(kube_pod_container_status_restarts_total[15m]) > 3
# Memory near the limit
max by (namespace, pod, container) (container_memory_working_set_bytes{container!=""})
  / max by (namespace, pod, container) (kube_pod_container_resource_limits{resource="memory"}) > 0.9
# A volume is filling up
kubelet_volume_stats_available_bytes / kubelet_volume_stats_capacity_bytes < 0.1
```

I didn't run these four in the lab. Test them with your own data. With `for: 10m` or more, a normal rollout won't trigger them.

**5. Acceptance tests:** delete one Prometheus pod and check that alerts still arrive. Drain a node. Add a test service that exceeds the limit, and confirm that only its own target goes down. Scale Alertmanager to zero, and see if the external watchdog calls you.

## What changes if…

**Follow-up:** “A year later there are five million series. Prometheus takes 15 minutes to restart and is killed for lack of memory during big rollouts. Buy bigger nodes, or change the design?”

<details>
<summary>Worked answer</summary>

First, find out what the growth consists of. If two metrics are responsible for half of it, that's a clean-up and not an architecture project. `/api/v1/status/tsdb` shows the largest ones.

If the growth is real, a bigger machine buys time, but the restart gets longer. Prometheus reads its write-ahead log again after each start, and that grows with the number of series. So I'd split it:

1. **By function first:** one pair for the platform (nodes, kubelet, kube-state-metrics), one or more for applications. Failures are separated, and each query knows where to look.
2. **By shards**, with the operator's `shards` field, only when one function is too large. Targets are distributed automatically, but no single Prometheus sees everything any more. You then need Thanos or Mimir for the queries, and rules that add up over all targets become harder.
3. **Keep less locally:** a few days, and the rest in object storage.

I'd also look at the interval. From 15 to 30 seconds halves the samples, but not the memory, because that depends on the series.

**Common mistake:** using horizontal shards to solve a cardinality problem. One bad metric spread over four shards is still the same number of series, plus three more Prometheus servers to operate.

</details>

## Practice and references

**Exercise:** For each symptom, name the source of the metric you'd use, and whether you'd page someone: (a) A pod has been `Pending` for 20 minutes. (b) A container uses 95% of its memory limit. (c) 3% of checkouts fail. (d) A node has 5% disk space left. (e) An HPA doesn't scale up.

<details>
<summary>Answer key</summary>

- **(a)** kube-state-metrics, `kube_pod_status_phase{phase="Pending"}`. cAdvisor can't know the pod, because no container is running. A ticket for the team, or a page if the service has lost capacity.
- **(b)** cAdvisor for usage, kube-state-metrics for the limit. A warning.
- **(c)** The application, or the ingress controller. **A page:** users notice.
- **(d)** Node Exporter. A page for the platform team if the trend shows it filling within hours, because the kubelet will start evicting pods.
- **(e)** kube-state-metrics: `kube_horizontalpodautoscaler_status_condition`, and current compared with maximum replicas. Then check whether Metrics Server works, because the HPA needs it. A ticket, unless latency suffers.

Only (c) is certainly a page. The others matter if they lead to something like (c).

</details>

**References**

- Official: [Prometheus Operator design](https://prometheus-operator.dev/docs/getting-started/design/) — Reading goal: learn the custom resources and how they select each other.
- Official: [Prometheus Operator troubleshooting](https://prometheus-operator.dev/docs/platform/troubleshooting/) — Reading goal: follow the checks for a ServiceMonitor that isn't picked up.
- Official: [Prometheus Operator high availability](https://prometheus-operator.dev/docs/platform/high-availability/) — Reading goal: compare replicas and shards.
- Official: [kube-state-metrics](https://github.com/kubernetes/kube-state-metrics) — Reading goal: understand how it differs from Metrics Server.
- Official: [Resource metrics pipeline](https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/) — Reading goal: see what autoscaling reads.
- Study: [kube-prometheus](https://github.com/prometheus-operator/kube-prometheus) — Reading goal: use its component list and ready-made rules as a starting point.

**Related:** [P-036 HPA doesn't scale](../02-practitioner/P-036-kubernetes-hpa-not-scaling.md) · [S-039 multi-tenant namespaces](S-039-kubernetes-multi-tenant-namespace-security.md) · [S-058 cardinality and recording rules](S-058-prometheus-cardinality-recording-rules-performance.md) · [L-039 SLOs for a Kubernetes platform](../04-lead/L-039-kubernetes-platform-slos-error-budget-policy.md)
