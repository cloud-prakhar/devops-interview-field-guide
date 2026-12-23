# S-050 · Google Cloud Well-Architected review: Cloud SQL or Spanner for a global SaaS database

> “Our SaaS runs on Cloud SQL for PostgreSQL in us-east1 with high availability. 40% of users are now in Europe and complain about latency. After another provider's regional outage, the board asked for ‘no data loss and back within 15 minutes if a region fails’. Engineering wants to move to Spanner. Review the design and recommend.”

**ID:** S-050 · **Band:** Senior · **Technology:** Google Cloud · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Well-Architected, Databases, Reliability, Performance · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Split the requirements:** read latency for Europe, write latency, recovery point objective (RPO) for a region loss, recovery time objective (RTO), and cost and migration effort. Different requirements have different answers.
- **Know the replication facts:**
  - Cloud SQL HA protects against **zone** failures with synchronous disk replication;
  - cross-region replicas, including Enterprise Plus **advanced DR**, use **asynchronous** replication, so a region loss can lose recent writes;
  - Spanner dual-region and multi-region configurations replicate **synchronously** with a write quorum across regions (99.999% availability).
- **Spanner's trade-offs:**
  - writes go through the **leader region**, so writes from far away still pay round-trip latency;
  - the PostgreSQL interface supports a **subset** of PostgreSQL;
  - migration is a project, not a switch.
- **Challenge the board's wording:** “no data loss” for *which* data? Often only payments and orders need RPO 0.
- **Use the framework's pillars** for the review, and finish with a phased recommendation.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd untangle three requests that are being treated as one.

**European latency.** Most of it is usually reads: product pages, dashboards. A Cloud SQL cross-region read replica in Europe, with the European app instances reading from it, plus caching, fixes most of that without changing databases. Writes from Europe still cross the Atlantic, and that's true with Spanner as well, because Spanner writes go through the leader region.

**Region failure, RPO and RTO.** Today Cloud SQL HA covers a zone, not a region. Cloud SQL Enterprise Plus advanced DR gives a designated DR replica in another region that can be promoted immediately, with a switchover back later. That's a good RTO story. But replication across regions is asynchronous, so in a sudden region loss, the last moments of writes can be lost. RPO is small, but not zero. Spanner in a dual-region or multi-region configuration commits each write to a quorum that spans regions, so losing a region doesn't lose committed data, and the SLA is 99.999%.

**So the real question** is whether the business needs RPO zero for everything, or only for some data. I'd ask finance and product to quantify a few seconds of lost orders.
- If a few seconds is acceptable, I'd do Cloud SQL Enterprise Plus with advanced DR and a European read replica now. It's cheaper and much less engineering, and we'd rehearse the failover.
- If RPO must be zero for payments, I'd move that domain to Spanner first, not the whole monolith. Spanner's PostgreSQL interface is a subset of PostgreSQL, so the migration needs schema and query work, and we should design keys to avoid hotspots. I'd put the default leader in the region where most writes come from.

Either way, the review covers the other pillars: test failovers on a schedule, alert on replication lag, and cost out each option before committing.”

</details>

## How it works and why

**Cloud SQL.**
- **HA (regional instance):** a primary and a standby in two zones, with writes replicated synchronously to both zones' disks. It protects against zone and instance failures.
- **Cross-region read replicas:** asynchronous. A replica can lag, so promoting it after a sudden region loss can lose recent transactions.
- **Enterprise Plus edition:**
  - 99.99% availability SLA, including maintenance (Enterprise: 99.95%, excluding maintenance);
  - sub-second downtime for planned operations;
  - **advanced DR:** a designated DR replica, immediate **replica failover**, and a **switchover** back with zero data loss once both sides are healthy.

**Spanner.**
- **Regional** configurations keep three read-write replicas in different zones (99.99%).
- **Dual-region and multi-region** configurations:
  - availability: 99.999%, and multi-region needs the Enterprise Plus edition;
  - **writes** are handled by the default leader region, and a write quorum forms across regions;
  - **latency:** lower read latency in several regions, and a small increase in write latency;
  - **reads:** outside the leader region, reads with staleness of at least 15 seconds perform best;
  - **leader-aware routing** sends read-write transactions from non-leader regions to the leader efficiently;
  - **moving the leader** updates metadata only; it doesn't move data.
- **External consistency:** transactions behave as if on a single machine, even across regions.
- **PostgreSQL interface:** a subset of the PostgreSQL dialect, plus Spanner features. PGAdapter lets PostgreSQL clients connect.

**The Well-Architected lens.** Reliability (RPO/RTO by data domain), performance (read versus write latency), cost optimization (Spanner capacity versus Cloud SQL instances plus replicas), operational excellence (failover drills, lag alerts), and security (data residency for European users).

The diagram shows the two candidate designs.

```mermaid
flowchart LR
  subgraph A["Option A: Cloud SQL Enterprise Plus"]
    P["Primary + HA standby<br/>us-east1"] -->|"async replication<br/>(RPO > 0)"| DR["DR replica<br/>europe-west1<br/>(also serves EU reads)"]
  end
  subgraph B["Option B: Spanner multi-region (payments)"]
    L["Leader region<br/>us"] <-->|"synchronous<br/>write quorum (RPO 0)"| RW["Other voting<br/>replicas"]
    L -->|"reads, incl. stale reads"| RO["Read replicas<br/>Europe"]
  end
  EU["EU users"] -->|"reads: local"| DR
  EU -->|"writes: cross-Atlantic<br/>in both options"| P
  EU -->|"reads: local, ≥15 s stale is fastest"| RO
  classDef sql fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef span fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef user fill:#fef3c7,stroke:#b45309,color:#78350f
  class P,DR sql
  class L,RW,RO span
  class EU user
```

## Worked example

**Turning the board's request into requirements** (values are illustrative and agreed with the business):

| Data domain | Share of writes | RPO on region loss | RTO | Read latency target (EU) |
| --- | --- | --- | --- | --- |
| Payments and orders | 10% | 0 | 15 min | 200 ms p95 page |
| User profiles, settings | 30% | 1 min | 1 h | 200 ms p95 page |
| Activity feed, analytics | 60% | 15 min | 4 h | best effort |

**Matching options to requirements:**

| Option | Payments RPO 0? | RTO 15 min? | EU reads | Effort | Notes |
| --- | --- | --- | --- | --- | --- |
| Today: Cloud SQL Enterprise + HA | No (no cross-region copy is ready) | No | Slow | — | Zone-resilient only |
| A: Cloud SQL Enterprise Plus + advanced DR + EU replica | **No** (async: small RPO) | Yes, if rehearsed | Good | Low: in-place edition upgrade, new replicas | Meets everything except payments RPO 0 |
| B: Spanner multi-region for everything | Yes | Yes (automatic) | Good with stale reads | **High:** full migration, PostgreSQL subset | Pays for global capacity for data that doesn't need it |
| A + B for payments only | Yes | Yes | Good | Medium: one domain migrates | Two databases to operate; cross-domain consistency by design |

**Recommendation, phased:**

1. **Now:** upgrade to Enterprise Plus in place, add a DR replica in Europe that also serves European reads, alert on replica lag, and rehearse failover and switchover each quarter.
2. **Next quarter:** if the business confirms RPO 0 for payments, build the payments domain on Spanner (multi-region, Enterprise Plus), with the default leader where most payment writes originate, and migrate with dual-writes and reconciliation.
3. **Revisit** once payments is live: does anything else really need RPO 0?

**Write latency, illustrative arithmetic:** if a European API instance is about 90 ms round trip from a US leader region, a transaction with 3 sequential statements spends about 270 ms just crossing the ocean, *on either database*. The fix is application design: fewer round trips per request (batch statements, one commit), or a leader closer to the writers. Not the database brand.

## What changes if…

**Follow-up:** “Legal now says European customers' personal data must stay in the EU. How does that change the recommendation?”

<details>
<summary>Answer</summary>

Residency becomes a hard constraint, which changes the shape:
- **Option A as designed fails:** European data written to a US primary violates the rule. You'd need a separate EU deployment (its own Cloud SQL primary and DR replica, both in EU regions) and route EU customers to it: a **regional cell** per jurisdiction.
- **Spanner:** choose configurations whose replicas are all in the EU for EU data, or use Spanner's geo-partitioning features to place rows by region. Then check which edition and configurations support that.
- **Global data** (product catalogue, non-personal reference data) can stay shared.
- **Organization policy** `gcp.resourceLocations` on the EU projects stops new resources being created outside allowed locations.

**Common mistake:** solving latency and DR first and discovering residency later. Residency decides *where* data can live, so it comes first in the design.

</details>

## Practice and references

**Exercise:** After moving payments to Spanner multi-region with the leader in the US, European checkout latency gets *worse* than before. Give three likely reasons and a fix for each.

<details>
<summary>Answer key</summary>

1. **More round trips:** the payment flow issues many small sequential statements, each crossing the ocean to the leader. **Fix:** batch mutations, use fewer statements per transaction, and avoid read-then-write patterns that need extra round trips.
2. **Strong reads from Europe:** reads that could tolerate staleness are being made as strong reads, which consult the leader. **Fix:** use stale reads (at least 15 seconds, per the docs' guidance) for data that allows it, served by nearby replicas.
3. **Leader placement:** the default leader is far from where most payment writes start. **Fix:** move the default leader to the read-write region nearest most writers; this changes metadata only.

Also check hotspots in key design (monotonically increasing keys), which raise latency regardless of geography.

</details>

**References**

- Official: [Google Cloud Well-Architected Framework](https://cloud.google.com/architecture/framework) — Reading goal: use the pillars to structure the review.
- Official: [Regional, dual-region and multi-region configurations](https://cloud.google.com/spanner/docs/instance-configurations) — Reading goal: compare availability, leader regions, write quorums and latency trade-offs.
- Official: [Spanner editions overview](https://cloud.google.com/spanner/docs/editions-overview) — Reading goal: see which edition multi-region configurations need.
- Official: [About disaster recovery in Cloud SQL](https://cloud.google.com/sql/docs/postgres/intro-to-cloud-sql-disaster-recovery) — Reading goal: learn replica failover, switchover and asynchronous replication.
- Official: [Introduction to Cloud SQL editions](https://cloud.google.com/sql/docs/editions-intro) — Reading goal: compare Enterprise and Enterprise Plus SLAs and availability features.
- Official: [PostgreSQL interface for Spanner](https://cloud.google.com/spanner/docs/postgresql-interface) — Reading goal: understand the dialect subset before planning a migration.
- Study: [TrueTime and external consistency](https://cloud.google.com/spanner/docs/true-time-external-consistency) — Reading goal: learn what external consistency guarantees.

**Related:** [S-045 Azure SQL zone redundancy versus failover groups](S-045-azure-sql-zone-redundancy-versus-failover-groups.md) · [P-050 Google Cloud Well-Architected review of a GKE service with Cloud SQL](../02-practitioner/P-050-google-cloud-well-architected-review-gke-cloud-sql.md) · [S-047 Organization policies and VPC Service Controls](S-047-google-cloud-vpc-service-controls-org-policy.md)
