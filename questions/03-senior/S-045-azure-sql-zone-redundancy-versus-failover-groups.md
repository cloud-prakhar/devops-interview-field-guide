# S-045 · Azure SQL: zone redundancy, failover groups, or both?

> “Our order database is Azure SQL Database, Business Critical, in one region. After an outage scare, leadership wants it ‘multi-region’. The business says it can tolerate one hour of downtime and five minutes of lost orders. What do you recommend, and what does each option really give us?”

**ID:** S-045 · **Band:** Senior · **Technology:** Azure · **Style:** Decision · **Roles:** SRE, Cloud Platform · **Domains:** Databases, Reliability, Cost · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Start from the recovery time objective (RTO) and recovery point objective (RPO)** — here 1 hour and 5 minutes — and match options to failure scenarios: zone failure, region failure, and "someone deleted the data".
- **Zone redundancy** protects against an availability zone failure inside the region: RTO typically under 30 seconds, RPO 0. On Premium and Business Critical it's at no extra cost.
- **Failover groups** protect against a regional outage with asynchronous geo-replication: RTO typically under 60 seconds once failover starts, RPO of 0 or more depending on replication lag. Listener names don't change after failover.
- **The failover policy is a real decision:** customer-managed (recommended; you decide when) versus Microsoft-managed (automatic only for widespread outages, after a grace period of at least one hour).
- **Neither protects against bad writes.** Point-in-time restore (PITR) and long-term retention cover deletion and corruption.
- **Cost and operations:** a geo-secondary must use the same service tier; a standby (DR-only) replica saves licensing costs; failover must be practised.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd separate the failures we're protecting against, because each option covers different ones.

**Zone failure.** Turning on zone redundancy spreads the database's replicas across availability zones in the region. Microsoft gives typical RTO under 30 seconds and RPO of zero, and on Business Critical it uses the existing replicas, so it's no extra cost. That's step one regardless.

**Region failure.** Zone redundancy can't help if the whole region is out. A failover group replicates the database asynchronously to a server in another region. Failover typically takes under 60 seconds once started, and the read-write listener name stays the same, so the app's connection string doesn't change. Data loss is whatever hadn't replicated yet, usually seconds, so it fits a five-minute RPO, but I'd monitor the replication lag to prove it.

**Who presses the button.** With a Microsoft-managed policy, Microsoft fails over only for a widespread regional outage and only after a grace period of at least an hour. That alone uses up our one-hour RTO. So I'd choose customer-managed failover: our on-call decides, using a runbook, within minutes of confirming the regional issue.

**Bad data.** Neither option helps if someone deletes rows; the deletion replicates instantly. That's what point-in-time restore is for, so I'd check retention and practise a restore.

**Cost.** The secondary must be the same service tier, which roughly doubles compute. If it's only for disaster recovery, designating it a standby replica saves the licensing part.

So my recommendation: zone redundancy now, a customer-managed failover group to the paired region, PITR checks, and a failover drill each quarter. Multi-region *active* writes would be a much bigger change and isn't needed for these targets.”

</details>

## How it works and why

**Microsoft's published targets.**

| Option | RTO (downtime) | RPO (data loss) |
| --- | --- | --- |
| High availability with zone redundancy | Typically less than 30 seconds | 0 |
| Disaster recovery with failover groups (customer-managed) or active geo-replication | Typically less than 60 seconds | 0 or more, depending on changes not yet replicated |
| Disaster recovery with geo-restore | Typically minutes or hours | Typically minutes or hours |

**Zone redundancy.**
- Available for General Purpose, Business Critical and Hyperscale (vCore), and Premium (DTU); not for Basic or Standard (DTU).
- On Premium and Business Critical, the zone-redundant configuration places existing replicas in different zones, so it's enabled at no extra cost.

**Failover groups versus active geo-replication.**

| | Active geo-replication | Failover groups |
| --- | --- | --- |
| Fail over several databases together | No | Yes |
| Connection string unchanged after failover | No | Yes |
| Multiple replicas | Yes | No |
| Secondary in the same region as primary | Yes | No |

- The read-write listener is a DNS CNAME, `<fog-name>.database.windows.net`, that points to the current primary. The read-only listener is `<fog-name>.secondary.database.windows.net`.
- Replication is **asynchronous**. On the primary, `sys.dm_geo_replication_link_status` shows `replication_lag_sec`.
- Primary and geo-secondary must have the **same service tier**; Microsoft strongly recommends matching compute size too, or the secondary may fall behind or be too small after failover.

**Failover policy.**
- **Customer-managed (recommended):** you initiate failover.
- **Microsoft-managed:** Microsoft initiates failover only for a widespread outage affecting many databases in the region, after the grace period expires. The grace period can't be set below one hour. Forced failover can lose data, because replication is asynchronous.

The diagram maps failures to protections.

```mermaid
flowchart LR
  Z["Zone failure"] -->|"zone redundancy:<br/>RTO under 30 s, RPO 0"| P1["Stay in region"]
  R["Region failure"] -->|"failover group, customer-managed:<br/>RTO under 60 s after decision"| P2["Secondary region"]
  D["Bad delete or<br/>corruption"] -->|"point-in-time restore"| P3["Restore to a<br/>new database"]
  R -.->|"Microsoft-managed:<br/>waits for grace period ≥ 1 h"| P2
  D -.->|"replicates instantly:<br/>HA and DR don't help"| P2
  classDef fail fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef prot fill:#dcfce7,stroke:#15803d,color:#14532d
  class Z,R,D fail
  class P1,P2,P3 prot
```

## Worked example

**The decision matrix** against RTO 1 hour and RPO 5 minutes (hypothetical prices: the primary costs USD 4,000/month; a same-size secondary costs the same, or USD 2,600/month as a licence-free standby):

| Option | Zone failure | Region failure | Bad delete | Extra monthly cost | Meets targets? |
| --- | --- | --- | --- | --- | --- |
| A. Single zone, PITR only | Downtime until recovery | Geo-restore: minutes to hours, RPO hours | PITR | USD 0 | No |
| B. Zone redundant + PITR | Seconds, RPO 0 | Geo-restore only | PITR | USD 0 on Business Critical | No, for region failure |
| C. B + failover group, Microsoft-managed | Seconds | Waits for a grace period of at least 1 hour, plus failover | PITR | USD 2,600–4,000 | Marginal: the grace period alone uses up the RTO |
| D. B + failover group, customer-managed | Seconds | Minutes: decision time plus under 60 s failover | PITR | USD 2,600–4,000 | **Yes** |

**Recommendation: D,** with the secondary as a standby replica if no read workloads run on it.

**Proving the RPO.** "Typically seconds" isn't evidence. Sample `replication_lag_sec` every minute and alert if it's above, say, 60 seconds for 10 minutes. Illustrative week of samples (not from a real system):

| Percentile | Lag |
| --- | --- |
| p50 | 1 s |
| p99 | 6 s |
| max (during a nightly bulk load) | 140 s |

The maximum is still under the five-minute RPO, but it shows when the risk peaks: during the bulk load. If the business adds a bigger batch job, the lag could exceed the RPO, so the alert matters.

**The runbook, in outline:**
1. Confirm a regional problem (Azure status, service health, our own probes from outside the region).
2. Incident commander decides to fail over; record the time.
3. Start the failover group failover to the secondary. Use planned failover if the primary is reachable (no data loss); forced failover if it isn't (possible data loss up to the current lag).
4. The app reconnects through the unchanged listener; verify writes.
5. Reconcile orders created in the lag window, if any were lost.
6. Fail back later, in a planned window.

## What changes if…

**Follow-up:** “The app servers are also in the primary region. Does the database failover group alone meet the one-hour RTO?”

<details>
<summary>Answer</summary>

No. The database will be in the secondary region with nothing to talk to it.
- **The whole path has to fail over:** app compute, secrets (Key Vault), networking (private endpoints in the secondary region and their DNS), and traffic routing (for example Azure Front Door or Traffic Manager).
- **Latency after failover:** if the app fails over but the database doesn't, or the other way round, every query crosses regions. Fail them over together.
- **Practise the whole thing.** A database failover tested on its own proves very little about a one-hour application RTO.
- **Decide what can wait.** Reporting and batch systems might accept a longer RTO and skip the second region.

**Common mistake:** choosing Microsoft-managed failover "so we don't have to do anything". It only triggers for widespread outages after a grace period of at least an hour, and it can't see an outage that affects only your application.

</details>

## Practice and references

**Exercise:** A second database, the product catalogue, is read-heavy, rebuilt nightly from another system, and the business accepts 8 hours of downtime and 24 hours of data loss. Which options from the matrix would you choose for it, and why might the answer be different from the order database?

<details>
<summary>Answer key</summary>

- **Choose:** zone redundancy if the tier supports it (cheap or free protection against the most likely failure), plus geo-restore for regional disasters. Geo-restore's RTO and RPO of minutes to hours fit 8 hours and 24 hours.
- **Even simpler:** because it's rebuilt nightly from another system, recovery could also be "re-run the build in the other region", as long as that system and pipeline survive the outage.
- **Why different:** the RTO and RPO are much looser, so a failover group would roughly double cost for no requirement. Match protection to each database's targets, not to the most critical one.

</details>

**References**

- Official: [Azure SQL Database business continuity overview](https://learn.microsoft.com/en-us/azure/azure-sql/database/business-continuity-high-availability-disaster-recover-hadr-overview?view=azuresql) — Reading goal: compare RTO and RPO for zone redundancy, failover groups and geo-restore.
- Official: [Failover groups overview and best practices](https://learn.microsoft.com/en-us/azure/azure-sql/database/failover-group-sql-db?view=azuresql) — Reading goal: learn listeners, failover policies and the grace period.
- Official: [Availability through local and zone redundancy](https://learn.microsoft.com/en-us/azure/azure-sql/database/high-availability-sla-local-zone-redundancy?view=azuresql) — Reading goal: see which tiers support zone redundancy and at what cost.
- Official: [Active geo-replication](https://learn.microsoft.com/en-us/azure/azure-sql/database/active-geo-replication-overview?view=azuresql) — Reading goal: learn the same-tier requirement and the standby replica option.
- Study: [sys.dm_geo_replication_link_status](https://learn.microsoft.com/en-us/sql/relational-databases/system-dynamic-management-views/sys-dm-geo-replication-link-status-azure-sql-database) — Reading goal: learn how to measure replication lag.

**Related:** [F-046 Azure Well-Architected review of App Service and Azure SQL](../01-foundations/F-046-azure-well-architected-review-app-service-sql.md)
