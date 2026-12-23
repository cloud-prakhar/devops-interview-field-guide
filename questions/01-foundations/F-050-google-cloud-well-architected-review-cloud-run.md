# F-050 · Google Cloud Well-Architected review of a Cloud Run service

> “A startup runs its API on Cloud Run with a Cloud SQL database. It uses the default service account, keeps the database password in an environment variable, deploys straight to 100% of traffic, and users complain about slow first requests in the morning. Last week a traffic spike exhausted the database's connections. Review it with the Google Cloud Well-Architected Framework.”

**ID:** F-050 · **Band:** Foundations · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Well-Architected, Security, Reliability, Performance · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **Use the framework's pillars** (operational excellence; security, privacy and compliance; reliability; cost optimization; performance optimization; sustainability) to organise findings, then **rank** them.
- **Security:** a dedicated, minimal **user-managed service account** instead of the default one (which may have been granted Editor automatically); secrets from **Secret Manager**, not plain environment variables; ingress restricted where possible.
- **Reliability and performance:** **minimum instances** to avoid slow starts; **maximum instances** to protect the database's connection limit; Cloud Run is regional and spreads traffic across zones automatically.
- **Operational excellence:** deploy new revisions with **no traffic**, then shift gradually; roll back by moving traffic.
- **Cost:** minimum instances cost money while idle; size them from real traffic, not fear.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd go through the framework's pillars and pick out what matters most here.

**Security first.** If no service account was chosen, Cloud Run uses the default one, and depending on organization policy that account may have been granted Editor on the whole project. Anyone who compromises the API gets that. I'd create a user-managed service account with only the roles the API needs, like Cloud SQL Client and Secret Manager access for its own secrets. I'd move the database password into Secret Manager and reference it from Cloud Run, and enforce the org policy that stops default service accounts getting Editor automatically.

**Reliability.** The connection exhaustion is a scaling mismatch. Cloud Run scales out instances, and each one opens its own pool of database connections, so an unbounded spike can open more connections than the database allows. I'd set maximum instances so that maximum instances times pool size stays under the database's limit, and check concurrency. Cloud Run is regional and already balances across zones, which covers a zone failure.

**Performance.** Slow first requests in the morning are cold starts after scaling to zero overnight. A small number of minimum instances keeps warm instances ready.

**Operational excellence.** Deploy with no traffic, test the new revision's URL, then shift traffic gradually. Rolling back is just moving traffic back.

**Cost.** Minimum instances are billed while idle, so I'd use one or two, sized from the morning traffic, rather than ten.

Order: service account and secrets, max instances, gradual rollouts, then min instances.”

</details>

## How it works and why

**The framework.** Google Cloud's Well-Architected Framework is organised into pillars: operational excellence; security, privacy and compliance; reliability; cost optimization; performance optimization; and sustainability.

**Cloud Run facts that drive the review.**
- **Service identity:** Cloud Run uses a service account as the service's identity. A user-managed service account with minimal permissions is recommended. If you don't specify one, the default service account is used, and depending on organization policy it may automatically have the Editor role. Google strongly recommends enforcing the `iam.automaticIamGrantsForDefaultServiceAccounts` organization policy constraint to disable that grant.
- **Secrets:** Cloud Run can expose Secret Manager secrets to a service as environment variables or mounted volumes.
- **Concurrency:** each instance handles many requests at once, configurable up to 1,000. Services deployed with the gcloud CLI or Terraform default to a maximum concurrency of 80 times the number of vCPUs.
- **Minimum instances** avoid slow container start times and reduce latency. With request-based billing, idle minimum instances are billed at a lower rate.
- **Maximum instances** cap scaling; you can use it to control costs or to limit connections to a backing service such as a database. It can be exceeded briefly during spikes.
- **Zones:** Cloud Run is regional. Traffic is automatically load-balanced across zones, and in a zonal failure traffic is routed to other zones.
- **Rollouts:** `gcloud run deploy --no-traffic` creates a revision that receives no traffic; `gcloud run services update-traffic` moves traffic between revisions.
- **Ingress:** the setting `internal-and-cloud-load-balancing` makes internet requests go through an external Application Load Balancer, where Cloud Armor, IAP and Cloud CDN can apply.

The diagram shows the reviewed design.

```mermaid
flowchart LR
  U["Users"] -->|"HTTPS"| LB["External Application<br/>Load Balancer + Cloud Armor"]
  LB -->|"ingress: internal and<br/>Cloud Load Balancing"| CR["Cloud Run service<br/>min 1, max 20 instances"]
  CR -->|"runs as"| SA["User-managed<br/>service account"]
  SA -->|"Cloud SQL Client"| SQL["Cloud SQL<br/>max connections"]
  SA -->|"secret accessor<br/>(one secret)"| SM["Secret Manager"]
  REV["New revision<br/>--no-traffic"] -->|"shift 5% → 50% → 100%"| CR
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef run fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef data fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ops fill:#fef3c7,stroke:#d97706,color:#78350f
  class U,LB edge
  class CR,SA run
  class SQL,SM data
  class REV ops
```

## Worked example

**The risk register** (findings come from the scenario; nothing was deployed):

| # | Pillar | Finding | Fix | Effort |
| --- | --- | --- | --- | --- |
| 1 | Security | Runs as the default service account, possibly with Editor | User-managed service account with Cloud SQL Client and access to one secret; enforce the automatic-grant org policy | Low |
| 2 | Security | Database password in a plain environment variable | Store in Secret Manager; reference it from the service | Low |
| 3 | Reliability | Spike exhausted database connections | Set maximum instances from the connection budget (below) | Low |
| 4 | Operational excellence | Every deploy goes to 100% at once | Deploy with `--no-traffic`, test the revision URL, shift traffic gradually | Low |
| 5 | Performance | Cold starts after overnight scale-to-zero | Minimum instances = 1 or 2 during business hours | Low, ongoing cost |
| 6 | Security | Service reachable directly from the internet | External load balancer with Cloud Armor; ingress `internal-and-cloud-load-balancing` | Medium |

**The connection budget for item 3** (hypothetical numbers):
- The Cloud SQL instance's `max_connections` is 200; keep 20 for admin and migrations → 180 for the app.
- Each Cloud Run instance's connection pool has at most 8 connections.
- Maximum instances = 180 ÷ 8 = **22**, rounded down to **20** for headroom, because the maximum can be briefly exceeded during spikes.
- With concurrency of 80 per instance, 20 instances can serve up to 1,600 concurrent requests. If that's not enough, the database is the bottleneck: add a connection pooler, use read replicas for reads, or size up the database. Don't raise maximum instances.

**The rollout for item 4** (commands from Cloud Run docs; not run here):

```bash
gcloud run deploy orders-api --image <region>-docker.pkg.dev/<project>/apps/orders-api:1.8.0 --no-traffic --tag canary
# test https://canary---orders-api-<hash>.a.run.app, then:
gcloud run services update-traffic orders-api --to-tags canary=10
gcloud run services update-traffic orders-api --to-latest
# rollback: gcloud run services update-traffic orders-api --to-revisions <previous-revision>=100
```

## What changes if…

**Follow-up:** “The startup's biggest customer wants the API to survive a full regional outage. What changes?”

<details>
<summary>Answer</summary>

- **Today:** Cloud Run already survives a zone failure within its region. A regional outage takes the API down.
- **Compute:** deploy the service to a second region and put a global external Application Load Balancer with serverless network endpoint groups (NEGs) in front, so traffic goes to a healthy region.
- **Data is the hard part:** Cloud SQL lives in one region. Add a cross-region read replica that can be promoted, decide who promotes it and how long that takes, and accept that recent writes may be lost.
- **Everything else:** secrets, images in Artifact Registry and configuration must be available in both regions.
- **Cost:** at least the second region's minimum instances, the replica and the load balancer. Agree the recovery time and data-loss targets with the customer first.

**Common mistake:** deploying the Cloud Run service to two regions and calling it multi-region, while both still depend on one Cloud SQL instance in the first region.

</details>

## Practice and references

**Exercise:** After the fixes, monthly cost rose. Using the risk register, list which changes added cost, estimate which is largest for a small startup, and suggest one way to reduce it without undoing the risk reduction.

<details>
<summary>Answer key</summary>

- **Added cost:** minimum instances (billed while idle), the external load balancer and Cloud Armor, and possibly a larger database if the connection review showed it was too small. The service account, Secret Manager reference and gradual rollouts cost little or nothing.
- **Largest for a small startup:** often the load balancer and Cloud Armor, or minimum instances if set too high.
- **Reduce without undoing:** schedule minimum instances (higher in business hours, zero at night if cold starts then are acceptable); defer the load balancer until there's a concrete threat or compliance need, keeping the other fixes.

</details>

**References**

- Official: [Google Cloud Well-Architected Framework](https://cloud.google.com/architecture/framework) — Reading goal: list the pillars and their main principles.
- Official: [Cloud Run service identity](https://cloud.google.com/run/docs/securing/service-identity) — Reading goal: learn why to use a user-managed service account and the Editor-grant risk.
- Official: [Set minimum instances](https://cloud.google.com/run/docs/configuring/min-instances) — Reading goal: understand how minimum instances reduce latency and how they're billed.
- Official: [Set maximum instances](https://cloud.google.com/run/docs/configuring/max-instances) — Reading goal: learn how to limit scaling to protect a database.
- Official: [Rollbacks, gradual rollouts and traffic migration](https://cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration) — Reading goal: learn `--no-traffic` and `update-traffic`.
- Official: [Restrict network ingress for Cloud Run](https://cloud.google.com/run/docs/securing/ingress) — Reading goal: compare the ingress settings.
- Study: [Understand zonal redundancy in Cloud Run](https://cloud.google.com/run/docs/zonal-redundancy) — Reading goal: see what Cloud Run does in a zone failure.

**Related:** [F-046 Azure Well-Architected review of App Service and Azure SQL](F-046-azure-well-architected-review-app-service-sql.md) · [F-011 Well-Architected review of a one-server website](F-011-well-architected-review-single-ec2-site.md)
