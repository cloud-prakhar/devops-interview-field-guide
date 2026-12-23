# L-044 · Leading a regional outage: when to fail over, and what the DR plan forgot

> “You're incident commander. Your company's shop runs in an Azure region that's having a major outage; Azure Service Health says Microsoft is investigating. You have a disaster recovery plan for a second region that's been tested once, a year ago. The shop has been down for 25 minutes. Talk me through the next two hours.”

**ID:** L-044 · **Band:** Lead · **Technology:** Azure · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Databases, Architecture · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **A decision framework, not heroics:** compare the expected outage length with the recovery time objective (RTO), and the data you'd lose by failing over with the recovery point objective (RPO). Agree the decision time with the business up front.
- **Know which failovers you control.** Customer-managed failover (Azure SQL failover groups, storage accounts) is yours to start. Some services fail over only when Microsoft decides (for example, Key Vault's replication to a paired region), which can take hours.
- **Data loss is measurable:** SQL replication lag, a storage account's **Last Sync Time**. Write them down before failing over.
- **Find the forgotten dependencies:** secrets, container images, DNS, identity, third-party allow lists. A plan tested a year ago will have drifted.
- **Run the incident:** roles, cadence of updates, a decision log, and a plan for failing back and restoring redundancy afterwards.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd set up the incident properly: I'm commanding, someone else leads operations, someone owns communications, and we post updates every 15 minutes. Then the question is: fail over now, or wait for Microsoft to fix the region?

That depends on two things I'd get quickly. One, what we know about the outage: Service Health's scope and any estimate, and whether our own probes show it's region-wide. Two, what failing over costs us: for the database, the current replication lag of the failover group; for blob storage, the account's Last Sync Time, because anything written after it is lost in an unplanned failover. And storage failover itself typically takes about an hour.

If our RTO is, say, two hours and there's no credible recovery estimate, I'd decide by around the 45-minute mark, not keep waiting. I'd record the decision and the accepted data loss in the incident log.

Before pressing the button, I'd check the dependencies the old plan may have missed: can the secondary region read secrets, pull images and resolve DNS? A common gap is a key vault whose cross-region failover is Microsoft-managed and may not happen for hours, or a container registry without geo-replication. If those are missing, failing over the database doesn't bring the shop back, so the work becomes standing up those dependencies in the second region.

Once we're running in the secondary, I'd verify real transactions, keep communicating, and plan the after-work: storage failed over is no longer geo-redundant until reconfigured, failback needs a planned window, and the post-incident review should turn every gap into a test we run every quarter.”

</details>

## How it works and why

**Who controls each failover.**

| Service | Failover | Data loss | Notes |
| --- | --- | --- | --- |
| Azure SQL Database (failover group, customer-managed policy) | You start it; typically under 60 s | Up to the replication lag for a forced failover | Microsoft-managed policy waits for a grace period of at least 1 hour |
| Azure Storage (GRS/GZRS) | Customer-managed unplanned failover; typically takes about an hour | Writes after the **Last Sync Time** | After failover, the account is LRS and no longer geo-redundant until you reconfigure it. Microsoft says not to rely on Microsoft-managed failover |
| Azure Key Vault (paired region) | Microsoft-managed | Changes not yet replicated | May be unavailable for several hours until Microsoft fails over; read-only afterwards; Private Link connections can take up to 20 minutes to re-establish |
| Azure Container Registry | Geo-replication (Premium SKU) serves pulls from replicas | n/a | Without it, the secondary region can't pull images from a registry in the failed region |

**Why the decision time matters.** Waiting costs downtime; failing over costs data (and effort to fail back). The right moment comes from the RTO, the time the failover itself takes, and how confident you are that the primary will return soon. Deciding that threshold during the incident, under pressure, is what goes wrong; agreeing it beforehand is the fix.

The diagram shows the decision.

```mermaid
flowchart TB
  START["Region outage detected"] --> SCOPE{"Region-wide?<br/>Credible recovery ETA?"}
  SCOPE -->|"ETA well inside RTO"| WAIT["Wait; prepare failover;<br/>update every 15 min"]
  SCOPE -->|"no ETA, or ETA beyond RTO"| CHECK["Record data-loss exposure:<br/>SQL lag, storage Last Sync Time"]
  CHECK --> DEPS{"Secondary can read secrets,<br/>pull images, resolve DNS?"}
  DEPS -->|"yes"| FO["Fail over: SQL, storage,<br/>app, traffic routing"]
  DEPS -->|"no"| FIX["Restore missing dependency<br/>in secondary first"]
  FIX --> FO
  WAIT -->|"ETA slips past threshold"| CHECK
  classDef start fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef act fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef done fill:#dcfce7,stroke:#15803d,color:#14532d
  class START start
  class SCOPE,DEPS q
  class WAIT,CHECK,FIX act
  class FO done
```

## Worked example

**A fictional incident timeline**, used as a tabletop exercise (times and values are illustrative). RTO 2 hours, RPO 15 minutes.

| Time | Event | Decision |
| --- | --- | --- |
| 08:40 | Shop errors spike; probes fail from outside the region | Incident declared; roles assigned |
| 08:55 | Service Health: region-wide issue, investigating, no ETA | Agree decision deadline: 09:25 |
| 09:05 | SQL failover group lag: 4 s. Orders storage account Last Sync Time: 08:31 | Exposure: about 9 minutes of uploaded receipts (inside RPO); orders data seconds |
| 09:10 | Dry run in ukwest: app pods start but crash: `Key Vault unreachable` | **Gap 1:** the app's only vault is in the failed region; its failover is Microsoft-managed |
| 09:15 | App pods also can't pull new images | **Gap 2:** container registry is Standard SKU in the failed region, no geo-replication |
| 09:25 | No ETA. Decide to fail over | Logged: accept up to 9 min receipt loss |
| 09:25–09:50 | Create a temporary vault in ukwest from the secrets escrow; point app config at it. Use images cached on the DR node pool (last week's release) | Running an older release accepted by product owner |
| 09:30 | SQL forced failover (seconds). Storage unplanned failover started | |
| 10:20 | Storage failover complete; front door routes to ukwest | Shop up at 10:20, 1 h 40 min after start: inside RTO, barely |
| Later | Storage is now LRS; reconfigure to GRS. Plan failback in a quiet window | |

**What the timeline teaches:**
- **The database was the easy part.** Both blockers were dependencies the plan didn't list: secrets and images.
- **The storage failover took about an hour,** as documented, so it dominated the timeline once started. Starting it earlier (in parallel with fixing gaps) would have saved time.
- **Deciding at a pre-agreed deadline** stopped "let's wait another 15 minutes" from eating the RTO.

**Actions from the review** (each with an owner and a date):
1. A vault per region for runtime secrets, kept in sync by the deployment pipeline.
2. Premium container registry with geo-replication to the DR region.
3. A dependency inventory per application, checked by a quarterly DR test in the secondary region.
4. A written failover decision rule: "no credible ETA within 45 minutes ⇒ fail over", agreed with the business.

## What changes if…

**Follow-up:** “Ten minutes after you fail over, Microsoft announces the primary region is recovering. Do you fail back immediately?”

<details>
<summary>Answer</summary>

No, not immediately:
- **Stability first.** Wait until the primary is confirmed healthy and stable, not just "recovering".
- **Failback is a new change with its own risk.** For storage, the account is now LRS in the new primary; you reconfigure geo-redundancy and wait for the initial copy before you can fail back with no data loss. For SQL, use a planned failover (it synchronises first, so no data loss).
- **Reconcile first:** if a forced failover lost transactions, decide how to recover or compensate before moving again.
- **Pick a quiet window** and tell customers, rather than causing a second disruption on the same day.
- **Or don't fail back at all,** if the secondary is a full equal: some teams alternate regions deliberately.

**Common mistake:** treating the DR region as "temporary" and rushing back, then discovering the failback path was never tested and causing a second outage.

</details>

## Practice and references

**Exercise:** Write a one-page DR test plan for this shop that would have found both gaps a year ago. Include what you'd run, how you'd check the result, and how you'd limit customer impact during the test.

<details>
<summary>Answer key</summary>

- **Scope:** start the full application stack in the DR region from scratch: compute, configuration, secrets, images, DNS, routing, database (as a readable secondary or a planned failover in a test copy).
- **Checks:** pods start and pass readiness; secrets resolved from a vault in the DR region; images pulled from a registry replica in the DR region; a synthetic order completes end to end; measured time from start to healthy.
- **Limiting impact:** run against a copy (or with traffic held at the primary), during a low-traffic window, with a rollback plan; use planned failovers where real data moves.
- **Output:** a list of failures, each with an owner, and the measured recovery time compared with the RTO. Repeat quarterly, and after major architecture changes.

</details>

**References**

- Official: [Azure Storage disaster recovery planning and failover](https://learn.microsoft.com/en-us/azure/storage/common/storage-disaster-recovery-guidance) — Reading goal: learn the failover types, Last Sync Time and why not to rely on Microsoft-managed failover.
- Official: [How customer-managed unplanned failover works](https://learn.microsoft.com/en-us/azure/storage/common/storage-failover-customer-managed-unplanned) — Reading goal: learn the duration and the LRS state after failover.
- Official: [Reliability in Azure Key Vault](https://learn.microsoft.com/en-us/azure/reliability/reliability-key-vault) — Reading goal: understand Microsoft-managed failover, expected downtime and read-only mode.
- Official: [Failover groups overview and best practices](https://learn.microsoft.com/en-us/azure/azure-sql/database/failover-group-sql-db?view=azuresql) — Reading goal: compare customer-managed and Microsoft-managed failover for SQL.
- Official: [Geo-replication in Azure Container Registry](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-geo-replication) — Reading goal: learn how replicas serve pulls and the Premium SKU requirement.
- Study: [What is Azure Service Health?](https://learn.microsoft.com/en-us/azure/service-health/overview) — Reading goal: learn how to read and alert on service issues affecting your resources.

**Related:** [S-045 Azure SQL zone redundancy versus failover groups](../03-senior/S-045-azure-sql-zone-redundancy-versus-failover-groups.md) · [L-043 Enterprise Azure landing zone with ExpressRoute](L-043-azure-enterprise-landing-zone-expressroute.md)
