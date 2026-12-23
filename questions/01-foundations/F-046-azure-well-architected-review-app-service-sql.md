# F-046 · Azure Well-Architected review of an App Service and Azure SQL app

> “A small team runs their booking site on one App Service instance with an Azure SQL database. The app connects with a SQL login whose password is in the app settings, the database is open to public networks, and they deploy straight to production. Use the Azure Well-Architected Framework to tell me the main risks and what you'd fix first.”

**ID:** F-046 · **Band:** Foundations · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Well-Architected, Reliability, Security, Databases · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- You know the **five pillars** (Reliability, Security, Cost Optimization, Operational Excellence, Performance Efficiency) and use them to find **specific risks**, not to recite definitions.
- You use the **service guides** for App Service and Azure SQL Database, which turn the pillars into concrete recommendations.
- You **prioritise**: identity and network exposure, and a tested restore, come before multi-region designs.
- You name the **trade-offs**: zone redundancy and Premium tiers cost more; a small team may accept some risk knowingly.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd walk the five pillars, using the App Service and Azure SQL service guides as checklists, and then rank what I find.

**Security** is the most urgent. A SQL password in app settings is a credential that can leak. I'd give the web app a managed identity, use Microsoft Entra authentication to the database, and then disable SQL authentication. I'd also stop exposing the database to public networks, using a private endpoint so the app reaches it privately.

**Reliability** next. One App Service instance has no redundancy. Moving to a Premium v3 plan with at least two instances, and turning on zone redundancy where the region supports it, spreads instances across availability zones. Azure SQL keeps point-in-time restore backups for seven days by default, but I'd prove a restore works and decide whether that retention fits the business.

**Operational Excellence:** stop deploying straight to production. Deployment slots let them deploy to staging, test, and swap. I'd add App Service health checks and alerts on errors.

**Performance Efficiency:** set autoscale limits from real load, not guesses.

**Cost Optimization:** every fix costs something, so I'd price the changes and set a budget alert. Slots run on the same plan, so they don't add instance cost.

My order would be: managed identity and private access to the database, a tested restore, slots and health checks, then zone redundancy if the uptime target justifies the extra cost.”

</details>

## How it works and why

**The framework.** The Azure Well-Architected Framework has five pillars:

| Pillar | Concern |
| --- | --- |
| Reliability | Resiliency, availability, recovery |
| Security | Data protection, threat detection and mitigation |
| Cost Optimization | Cost modelling, budgets, reducing waste |
| Operational Excellence | Observability, DevOps practices, safe deployment |
| Performance Efficiency | Scalability, load testing |

Microsoft publishes **service guides** that apply the pillars to individual services. There's also a free self-assessment, the Azure Well-Architected Review.

**What the App Service guide recommends (relevant here).**
- Choose the Premium v3 tier for production workloads and set minimum and maximum worker counts from capacity planning.
- Spread instances across availability zones. Zone redundancy needs a Premium v2 to v4 plan and a minimum of two instances, in a region and scale unit that support zones.
- Use the **health check** feature. App Service pings a path, and when scaled out it excludes unhealthy instances from serving requests.
- Use **deployment slots** to deploy, test and then swap into production. Slots run in the same compute as production, so they don't add instance cost. They need the Standard, Premium or Isolated tier.

**What the Azure SQL Database guide recommends.**
- Use Microsoft Entra ID for authentication and consider allowing Microsoft Entra authentication only, disabling SQL-based logins.
- Use Private Link (private endpoints) so you can disable public access.
- Build redundancy with zone redundancy, and for regional failures with active geo-replication or failover groups.
- Choose a service tier that fits the usage pattern; serverless suits intermittent, unpredictable use that can tolerate a warm-up delay.

**Backups.** Azure SQL Database keeps enough backups for point-in-time restore (PITR) within the last seven days by default. Retention can be set from 1 to 35 days (1 to 7 for Basic).

The diagram shows the reviewed target design.

```mermaid
flowchart LR
  U["Users"] -->|"HTTPS"| APP["App Service<br/>Premium v3, 2+ instances,<br/>zone redundant"]
  SLOT["Staging slot"] -->|"test, then swap"| APP
  APP -->|"managed identity token<br/>(no password)"| SQL["Azure SQL Database<br/>Entra auth only"]
  APP -.->|"private endpoint<br/>public access off"| SQL
  SQL -->|"PITR backups,<br/>restore tested"| BK["Backups"]
  HC["Health check +<br/>alerts"] -->|"remove unhealthy<br/>instance"| APP
  classDef user fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef app fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef data fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ops fill:#fef3c7,stroke:#d97706,color:#78350f
  class U user
  class APP,SLOT app
  class SQL,BK data
  class HC ops
```

## Worked example

**The risk register** for the booking site, ranked by impact and effort (all findings come from the scenario; nothing was deployed):

| # | Pillar | Finding | Risk | Fix | Effort |
| --- | --- | --- | --- | --- | --- |
| 1 | Security | SQL login password in app settings | Leaked password gives full database access | System-assigned managed identity, database user for it, Entra-only authentication | Low |
| 2 | Security | Database reachable from public networks | Brute force and exposure if any credential leaks | Private endpoint; disable public network access | Medium |
| 3 | Reliability | Nobody has tested a restore | Backups may not meet recovery needs | Restore to a new database each quarter; record the time taken | Low |
| 4 | Operational Excellence | Deploys go straight to production | Bad deploy is instantly live; no easy rollback | Staging slot, test, swap; swap back to roll back | Low |
| 5 | Operational Excellence | No health check or alerts | Broken instance keeps serving errors | Health check path plus alert on HTTP 5xx rate | Low |
| 6 | Reliability | Single instance, one zone | Instance or zone failure takes the site down | Premium v3, two or more instances, zone redundancy | Medium, ongoing cost |
| 7 | Cost Optimization | No budget | Surprise bills after the changes above | Budget and alert on the resource group | Low |

**Weighing item 6.** With hypothetical prices of USD 75/month for the current single instance and USD 150/month per Premium v3 instance, two zone-redundant instances cost about USD 300/month, roughly four times today's bill. Whether that's worth it depends on the business's uptime target and what an hour of downtime costs. The review's job is to make that trade-off explicit, not to apply every recommendation.

**What "done" looks like for item 1:**
1. Enable the web app's system-assigned identity.
2. Create a contained database user for that identity and grant only the roles the app needs.
3. Change the connection string to use Entra authentication (no password).
4. Remove the old SQL login's password from app settings and rotate it.
5. Turn on Microsoft Entra-only authentication for the server.

## What changes if…

**Follow-up:** “The client says ‘the region could go down, so we want multi-region’. Is that the next step?”

<details>
<summary>Answer</summary>

Probably not yet:
- **Fix the cheaper, likelier risks first.** Leaked credentials, a bad deploy or an untested restore are much more likely than a regional outage.
- **Zone redundancy first.** It protects against a datacentre failure within the region at a lower cost and complexity than a second region.
- **If they really need regional resilience**, define the recovery time and recovery point objectives (RTO and RPO) first. Then the design is a second App Service in a paired region, a failover group for the database (its listener endpoints don't change during geo-failover), and global traffic routing, plus regular failover drills.
- **Cost:** roughly double the compute, plus replication and operational effort.

**Common mistake:** treating the Well-Architected review as "implement everything". Every recommendation has a cost; the review should end with a ranked list and the trade-offs the business accepts.

</details>

## Practice and references

**Exercise:** Open the Azure App Service service guide and the Azure SQL Database service guide. For the booking site, write one more finding per pillar that isn't in the risk register above, with its fix and a rough effort.

<details>
<summary>Answer key</summary>

Example answers (others are fine if they're grounded in the guides):
- **Reliability:** no auto-heal rules for known failure patterns → define an auto-heal condition and action (low).
- **Security:** no vulnerability scanning on the database → enable Microsoft Defender for SQL vulnerability assessment (low, has a cost).
- **Cost Optimization:** the test database runs all the time → consider the serverless tier for intermittent use (low).
- **Operational Excellence:** infrastructure created by hand in the portal → describe it in Bicep or Terraform and deploy from a pipeline (medium).
- **Performance Efficiency:** no load test → load test the booking flow and set autoscale rules from the results (medium).

</details>

**References**

- Official: [Azure Well-Architected Framework pillars](https://learn.microsoft.com/en-us/azure/well-architected/pillars) — Reading goal: learn the five pillars and their concerns.
- Official: [Architecture best practices for Azure App Service (Web Apps)](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/app-service-web-apps) — Reading goal: list the App Service recommendations per pillar.
- Official: [Architecture best practices for Azure SQL Database](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-sql-database) — Reading goal: list the Azure SQL recommendations, especially identity and Private Link.
- Official: [Reliability in Azure App Service](https://learn.microsoft.com/en-us/azure/reliability/reliability-app-service) — Reading goal: learn the requirements for zone redundancy.
- Official: [Automated backups in Azure SQL Database](https://learn.microsoft.com/en-us/azure/azure-sql/database/automated-backups-overview?view=azuresql) — Reading goal: learn the default PITR retention and its range.
- Official: [Set up staging environments in Azure App Service](https://learn.microsoft.com/en-us/azure/app-service/deploy-staging-slots) — Reading goal: learn how slots and swaps work, and which tiers support them.
- Study: [Azure Well-Architected Review assessment](https://learn.microsoft.com/en-us/assessments/azure-architecture-review/) — Reading goal: try the self-assessment on a workload you know.

**Related:** [F-011 Well-Architected review of a one-server website](F-011-well-architected-review-single-ec2-site.md) · [F-045 Reading a Key Vault secret with a managed identity](F-045-azure-managed-identity-to-key-vault.md)
