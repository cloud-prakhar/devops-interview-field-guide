# L-007 · Move a 3 TB PostgreSQL database to Aurora with at most 15 minutes of downtime

> “Our main RDS for PostgreSQL database is 3 TB and growing. The business has agreed to move it to Aurora PostgreSQL, but the maximum write downtime they'll accept is 15 minutes, in one maintenance window. Which migration method do you choose, how do you prove it will fit, and what's the rollback?”

**ID:** L-007 · **Band:** Lead · **Technology:** AWS · **Style:** Decision · **Roles:** Cloud Platform, SRE · **Domains:** Databases, Reliability · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You compare migration methods by **what happens during the cutover window**, not by how long the bulk copy takes: snapshot restore, an Aurora read replica, native logical replication, and AWS Database Migration Service (DMS) with change data capture (CDC).
- You know each method's **constraints**: same Region and account and a compatible version for the Aurora read replica, and for logical replication, DDL and sequences that aren't replicated.
- You **rehearse** the cutover with a timed runbook and set go/no-go criteria, so “15 minutes” is evidence, not hope.
- You define a **rollback** that is honest about data written after cutover, and you decide how long you keep the old database.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A snapshot restore is out: restoring 3 TB and catching up would take hours of write downtime. So I need a method that copies the data while the source is live and only stops writes for the final switch.

If the source and target are in the same Region and account, and Aurora offers the same or a higher minor version of our engine, the Aurora read replica method is the simplest. Aurora replicates from the RDS instance; at cutover we stop writes, check that the replica has replayed past the source's last WAL position, promote it, and point the applications at the new endpoint. AWS notes that creating the replica can take several hours per terabyte, but that's before the window, not in it.

If we need more control, for example a different account or a rollback path, I'd use logical replication or DMS with CDC. It's more work: schema changes have to be frozen or applied by hand, and sequences have to be reset on the target before cutover, because logical replication doesn't carry sequence changes.

Either way, we rehearse the full cutover on a production-sized copy at least twice and time every step. Go/no-go: replication lag under a few seconds, rehearsal under 10 minutes, a snapshot taken before cutover. Rollback before we open writes on Aurora is trivial, just point back. After writes start, rolling back loses data unless we have reverse replication, so we keep the old instance for a week and accept that rollback after go-live is a ‘forward fix’ decision.”

</details>

## How it works and why

**What the downtime budget constrains.** Copying 3 TB is a long job, but it can happen while the source keeps serving. The budget only has to cover the **cutover**: stop writes, let the last changes arrive, switch connections, and verify. Choose the method whose cutover fits.

| Method | How data moves | Cutover steps | Constraints | Rollback before/after go-live |
| --- | --- | --- | --- | --- |
| Snapshot restore | Restore an RDS snapshot to Aurora | Stop writes for the whole restore and catch-up | Downtime scales with size | Easy / data loss |
| Aurora read replica | Aurora replicates from the RDS instance | Stop writes, compare WAL positions, promote, repoint | Same Region and account; Aurora version equal or higher minor in the same major | Easy / data loss without reverse replication |
| Native logical replication | Publication on source, subscription on Aurora | Stop writes, wait for lag 0, reset sequences, repoint | DDL not replicated; sequences not replicated; tables need a replica identity for updates and deletes | Easy / possible with reverse replication |
| DMS full load plus CDC | DMS copies, then applies changes | Stop writes, wait for CDC to drain, validate, repoint | Uses logical replication slots on the source; check the DMS PostgreSQL source limitations; DMS data validation available | Easy / possible with a reverse task |

**The Aurora read replica method in detail.** AWS documents this method for RDS for PostgreSQL to Aurora PostgreSQL. It's available only within the same Region and account, and only if Aurora offers the same version or a higher minor version in the same major family. AWS also recommends turning **off automatic minor version upgrades** on the source early in planning, so the source doesn't move to a version Aurora doesn't support yet. Creating the replica can take several hours per terabyte. To promote:
1. Stop all writes on the source.
2. On the source, read the current WAL position with `SELECT pg_current_wal_lsn();`.
3. On the Aurora replica, check that `SELECT pg_last_wal_replay_lsn();` is greater.
4. Promote the replica cluster, which becomes a standalone Aurora cluster with a writer.

**Logical replication caveats.** The PostgreSQL documentation lists restrictions: the schema and DDL aren't replicated, and sequence changes aren't replicated, so the subscriber's sequences keep the last synchronised value. Before opening writes on the target, set each sequence above the source's current value, or new inserts will collide with existing keys.

**Rehearsal is the evidence.** Restore a production-sized copy, set up the same replication, and run the full cutover runbook with a stopwatch. The rehearsal finds the slow steps: connection pools that don't drain, DNS caching (S-004), application config pushes, and post-cutover checks that take longer than expected.

The diagram shows the read replica cutover timeline. Green is before the window, amber is the window, blue is after go-live.

```mermaid
flowchart LR
  A["Days before: create Aurora read replica<br/>several hours per TB"] -->|"Lag near zero, rehearsed twice"| B["T-10 min: snapshot of source<br/>go/no-go check"]
  B -->|"T0: stop writes"| C["Compare WAL LSN<br/>source vs replica"]
  C -->|"Replica ahead"| D["Promote replica cluster"]
  D -->|"Repoint apps to cluster endpoint"| E["Smoke tests, open writes<br/>target T+10 min"]
  E -->|"Keep source 7 days, read-only"| F["Decommission after sign-off"]
  C -.->|"No-go: lag not closing"| R["Abort: resume writes on source"]
  classDef pre fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef win fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef post fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef abort fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class A,B pre
  class C,D,E win
  class F post
  class R abort
```

## Worked example

**Rehearsal timing** from two rehearsals on a production-sized copy (illustrative):

| Step | Rehearsal 1 | Rehearsal 2 | Budget |
| --- | --- | --- | --- |
| Stop writes (feature flag, drain workers) | 3 min 40 s | 1 min 10 s | 2 min |
| Compare LSNs | 30 s | 20 s | 1 min |
| Promote replica cluster | 6 min 50 s | 6 min 20 s | 7 min |
| Repoint apps (config push, pool restart) | 4 min 30 s | 1 min 50 s | 2 min |
| Smoke tests | 2 min | 1 min 30 s | 2 min |
| **Total** | **17 min 30 s** | **11 min 10 s** | **≤ 15 min** |

Rehearsal 1 missed the budget because workers kept writing for minutes after the flag, and app pods restarted one by one. Both were fixed before rehearsal 2. The promotion step dominates and can't be optimised much, which is why the other steps must be fast.

**Cutover commands** (cluster names are placeholders):

```sql
-- On the source, after writes have stopped
SELECT pg_current_wal_lsn();
-- On the Aurora replica: must be greater than the value above
SELECT pg_last_wal_replay_lsn();
```

```bash
aws rds create-db-snapshot --db-instance-identifier orders-pg --db-snapshot-identifier orders-pg-precutover
aws rds promote-read-replica-db-cluster --db-cluster-identifier orders-aurora
aws rds wait db-cluster-available --db-cluster-identifier orders-aurora
```

**Go/no-go criteria at T-10 minutes:** replica lag under 5 seconds for the last 30 minutes; pre-cutover snapshot started; both rehearsals completed, the latest within budget; on-call database engineer and application owners present; rollback owner named.

## What changes if…

**Follow-up:** “Legal now says we must be able to roll back to the old database for 48 hours after go-live, with no data loss. Does your choice change?”

<details>
<summary>Worked answer</summary>

Yes. The read replica method has no built-in path back: after promotion, new writes exist only in Aurora. To roll back without losing data, changes must flow back to the old database. Use logical replication (or DMS with CDC) for the forward migration, and after cutover set up **reverse** replication from Aurora to the old RDS instance, keeping it current for 48 hours. Rollback is then another short cutover in the opposite direction, with the same sequence reset step. Costs: both databases run for 48 hours, the team has to freeze DDL for the period, and the forward and reverse paths need rehearsal. Put the extra cost and effort in front of legal and the business so the requirement is a conscious choice.

**Common mistake:** claiming “we can roll back by pointing to the old database” after writes have started on the new one. That silently discards every transaction since cutover.

</details>

## Practice and references

**Exercise:** Locally, run two PostgreSQL containers. On the first, create a table with a `serial` primary key and a publication; on the second, the same table and a subscription. Insert rows on the source, confirm they arrive, then check the sequence value on the subscriber. Fix it with `setval` before inserting on the subscriber.

<details>
<summary>Answer key</summary>

Rows replicate, but the subscriber's sequence stays where it was when the table was created (for example `1`), because sequence changes aren't replicated. An insert on the subscriber then fails with a duplicate key error. Fix with `SELECT setval('t_id_seq', (SELECT max(id) FROM t));` on the subscriber, or set it to the source's current value plus a safety margin. Teardown: stop and remove the two containers. Nothing runs in the cloud, so there is no charge.

</details>

**References**

- Official: [Migrating data to Amazon Aurora with PostgreSQL compatibility](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Migrating.html) — Reading goal: compare the snapshot, read replica, S3 import and DMS options.
- Official: [Migrating using an Aurora read replica](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Migrating.RDSPostgreSQL.Replica.html) — Reading goal: learn the version and account constraints and the promotion steps.
- Official: [PostgreSQL logical replication restrictions](https://www.postgresql.org/docs/current/logical-replication-restrictions.html) — Reading goal: know what logical replication doesn't carry, especially DDL and sequences.
- Official: [Using a PostgreSQL database as an AWS DMS source](https://docs.aws.amazon.com/dms/latest/userguide/CHAP_Source.PostgreSQL.html) — Reading goal: check prerequisites and limitations for full load plus CDC.
- Study: [AWS DMS data validation](https://docs.aws.amazon.com/dms/latest/userguide/CHAP_Validating.html) — Reading goal: see how to compare source and target rows before cutover.

**Related:** [S-004 Aurora failover errors](../03-senior/S-004-aurora-failover-errors.md) · [P-002 RDS connection exhaustion](../02-practitioner/P-002-rds-connection-exhaustion.md) · [L-001 second region decision](L-001-second-region-for-contractual-rto.md)
