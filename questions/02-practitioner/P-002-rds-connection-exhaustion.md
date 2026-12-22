# P-002 · “Too many clients” during a traffic spike

> “Traffic doubled this morning, Auto Scaling added app servers, and now the app logs say `FATAL: sorry, too many clients already` from our RDS PostgreSQL database. CPU on the database is only 35%. Talk me through it.”

**ID:** P-002 · **Band:** Practitioner · **Technology:** AWS · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Databases, Performance, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You tie the error to a **hard limit** (`max_connections`) and to the **multiplication** of app instances × pool size, rather than to database CPU or query load.
- You **separate hypotheses** (scale-out arithmetic, a connection leak or `idle in transaction` sessions, slow queries holding connections) and name the evidence that confirms or rules out each.
- You mitigate fast and safely, verify recovery with metrics, and prevent recurrence by **sizing pools from concurrency**, adding RDS Proxy where it fits, and alarming before the limit.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“That error means PostgreSQL refused a new connection because it's at `max_connections`. With CPU at 35%, the database isn't overloaded with work. It's out of connection slots.

My first suspect is arithmetic. On RDS PostgreSQL, the default `max_connections` comes from instance memory, so a 16-gigabyte instance allows somewhere around 1,700. If each app server's pool can open 50 connections and we went from 6 to 24 servers, that's 1,200 possible connections from the app alone, plus workers, cron jobs and admin sessions.

I'd confirm three things. First, CloudWatch `DatabaseConnections` against the limit. Second, `pg_stat_activity` grouped by state: mostly `idle` means oversized pools, and `idle in transaction` means a leak. Third, whether the spike lines up with the scale-out.

To mitigate, I'd cap the Auto Scaling group's maximum for now and reduce the pool size by configuration, then terminate stale `idle in transaction` sessions.

For prevention, I'd size pools from real concurrency. Throughput times query time tells me how many connections are actually busy, usually far fewer than the pool allows. I'd also put RDS Proxy in front if connection churn or scale-out is spiky, and alarm at 80% of the limit.”

</details>

## How it works and why

**Where the limit comes from.** For RDS for PostgreSQL, AWS documents the default as `LEAST({DBInstanceClassMemory/9531392}, 5000)`. `DBInstanceClassMemory` is memory available to the database engine, a little less than the instance's nominal memory, so a 16 GiB instance lands in the high hundreds to low thousands. A few slots are reserved for superusers. Every connection is a PostgreSQL backend process with its own memory, so raising the limit trades connection slots for less memory for caching, not something free.

**How scale-out multiplies connections.** Each app instance holds a connection pool. Worst-case demand is:

`app instances × max pool size + other clients (workers, cron, migrations, monitoring, admins)`

Auto Scaling responds to *web* load and has no idea about database slots. Doubling instances doubles potential connections, even if the database could easily handle the extra queries.

**Connections needed ≠ connections opened.** By Little's law, the number of connections *actively busy* ≈ query throughput × average query time. 3,000 queries/second × 20 ms = **60 busy connections** on average. Pools far larger than that mostly hold idle connections, which still cost slots and memory.

**Hypotheses and evidence (observations versus guesses):**

| Hypothesis | Evidence that confirms | Evidence that rules it out |
| --- | --- | --- |
| A. Pool size × instance count exceeds the limit | `DatabaseConnections` climbs in steps with each new instance; most sessions `idle` | Connections high *before* scale-out |
| B. Connection leak (`idle in transaction`) | Many sessions `idle in transaction` with old `state_change`; count grows steadily | Few such sessions |
| C. Slow queries hold connections longer | Many `active` sessions; `wait_event` shows locks; latency up before errors | Active sessions low; latency normal until connections refused |
| D. Something else opened connections (batch job, migration) | `usename`/`application_name` dominated by a non-web client | Web app owns most sessions |

**Mitigation, in order of safety:**
1. **Stop making it worse.** Set the Auto Scaling group's max to the current size. Requests still flow, and no new pools open.
2. **Reduce pool size** through configuration, for example from 50 to 10 per instance, with a rolling restart.
3. **Clear stuck sessions.** `pg_terminate_backend` on `idle in transaction` sessions older than a few minutes. These transactions are abandoned anyway.
4. **Rollback trigger:** if a deploy in the last hour changed pool settings or an ORM version, roll back first and analyse later.

**Recovery signals:** `DatabaseConnections` back below ~70% of the limit, app 5xx rate back to baseline, no new `too many clients` errors for 15 minutes, and `FreeableMemory` stable.

**Prevention:**
- A pool-size budget: `instances_max × pool_max + others ≤ 0.8 × max_connections`.
- `idle_in_transaction_session_timeout` in the DB parameter group, so leaks heal themselves.
- **RDS Proxy.** AWS documents that it keeps a connection pool to the database, reuses connections, and queues or throttles client connections it can't serve immediately. Latency may rise, but the database isn't overwhelmed. It is especially useful for Lambda or highly elastic fleets. Watch for session pinning, which reduces reuse.
- A CloudWatch alarm on `DatabaseConnections` > 80% of the limit for 5 minutes.

Read the diagram top to bottom. Blue boxes are observations, amber diamonds are the hypothesis tests, red boxes are causes, and green boxes are the fixes.

```mermaid
flowchart TD
  Obs["Observed: 'too many clients',<br/>DB CPU 35%, ASG grew 6 to 24"] --> Q1{"Connections stepped up<br/>with each new instance?"}
  Q1 -->|Yes| A["Cause A: pools × instances<br/>exceed max_connections"]
  Q1 -->|No| Q2{"Many 'idle in transaction'<br/>with old timestamps?"}
  Q2 -->|Yes| B["Cause B: connection leak"]
  Q2 -->|No| Q3{"Many 'active' sessions<br/>waiting on locks?"}
  Q3 -->|Yes| C["Cause C: slow queries hold connections"]
  A -->|"Cap ASG max, shrink pools"| Fix1["Mitigated"]
  B -->|"Terminate stale sessions, set timeout"| Fix1
  C -->|"Kill blocker, fix query"| Fix1
  Fix1 -->|"Prevent"| Prev["Pool budget, RDS Proxy,<br/>alarm at 80%"]
  classDef obs fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef cause fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef fix fill:#dcfce7,stroke:#15803d,color:#14532d
  class Obs obs
  class Q1,Q2,Q3 q
  class A,B,C cause
  class Fix1,Prev fix
```

## Worked example

**Read-only evidence first.** You need `psql` with a monitoring role and AWS CLI v2. The output is illustrative.

```sql
SHOW max_connections;                       -- 1708
SELECT state, count(*) FROM pg_stat_activity GROUP BY state ORDER BY 2 DESC;
--        state         | count
-- idle                 | 1419    <- most connections do nothing: pools are oversized
-- active               |   57    <- matches ~3,000 qps x ~20 ms
-- idle in transaction  |   12
SELECT application_name, usename, count(*) FROM pg_stat_activity
GROUP BY 1,2 ORDER BY 3 DESC LIMIT 5;       -- which client owns the sessions?
SELECT pid, now() - state_change AS stuck_for, left(query, 60)
FROM pg_stat_activity WHERE state = 'idle in transaction' ORDER BY stuck_for DESC LIMIT 5;
```

```bash
aws cloudwatch get-metric-statistics --namespace AWS/RDS --metric-name DatabaseConnections \
  --dimensions Name=DBInstanceIdentifier,Value=orders-db --statistics Maximum \
  --start-time "$(date -u -d '3 hours ago' +%FT%TZ)" --end-time "$(date -u +%FT%TZ)" --period 300 \
  --query 'sort_by(Datapoints,&Timestamp)[].[Timestamp,Maximum]' --output text
```

**Diagnosis:** 1,419 idle and 57 active means hypothesis A. Steps in the metric match the scaling activity times.

**Mitigation (change-controlled):**

```bash
aws autoscaling update-auto-scaling-group --auto-scaling-group-name orders-web --max-size 24   # freeze growth
# app config: DB_POOL_MAX=10 (was 50); rolling restart via your deploy tool
```

```sql
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
WHERE state = 'idle in transaction' AND now() - state_change > interval '5 minutes';
```

**New budget:** 24 instances × 10 + 40 (workers) + 10 (admin) = 290 ≪ 0.8 × 1,708. That leaves headroom to scale to 100+ instances.

**What can go wrong:** shrinking pools *too* far. If busy connections per instance at peak exceed the pool size, requests queue in the app and latency rises. Check the pool's wait-time metric after the change.

## What changes if…

**Follow-up:** “The team wants to raise `max_connections` to 5,000 instead. Good idea?”

<details>
<summary>Worked answer</summary>

Usually not as the main fix. Each PostgreSQL connection is a separate process with its own memory. Thousands of mostly idle backends eat memory that would otherwise cache data, and they add scheduling and lock-management overhead. Performance can get worse under load even though errors disappear. The real need here is about 60 busy connections. Fix the multiplication with smaller pools, RDS Proxy or PgBouncer, and keep `max_connections` near the default unless measurements show the instance has memory to spare.

**Common mistake:** treating the limit as the problem and raising it under pressure. It moves the failure from a clear error (“too many clients”) to a vaguer one (memory pressure, swapping, slow queries) that is harder to diagnose. A temporary bump can buy time, but record it and roll it back.

</details>

## Practice and references

**Exercise:** A service runs at 1,800 queries/second, with a p50 query time of 8 ms and a p99 of 120 ms. Auto Scaling ranges from 4 to 40 instances. The database allows 1,700 connections, and you keep 20% headroom. What pool size per instance would you choose, and why not size it from p50?

<details>
<summary>Answer key</summary>

Average busy connections ≈ 1,800 × 0.008 ≈ 15. Under bad tail latency, ≈ 1,800 × 0.12 ≈ 216 in the worst case if everything were slow. The budget is 0.8 × 1,700 = 1,360, minus about 60 for other clients ≈ 1,300. At 40 instances, 1,300 / 40 ≈ 32 per instance as a hard cap. A pool of ~10 per instance covers normal load with burst room (40 × 10 = 400 > 216), well under the cap. Sizing from p50 alone (15 / 40 < 1 per instance) would queue requests whenever queries slow down.

</details>

**References**

- Official: [Quotas and constraints for Amazon RDS — maximum connections](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html) — Reading goal: find the default `max_connections` formula for each engine.
- Official: [Amazon RDS Proxy](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy.html) — Reading goal: understand pooling, queuing and throttling, then read the linked best practices on pinning.
- Official: [PostgreSQL — The Cumulative Statistics System (pg_stat_activity)](https://www.postgresql.org/docs/current/monitoring-stats.html) — Reading goal: learn the `state` values and `state_change` column used above.
- Study: [PostgreSQL — Connections and authentication settings](https://www.postgresql.org/docs/current/runtime-config-connection.html) — Reading goal: read the cost of `max_connections` and the reserved connection settings.

**Related:** [P-001 three-tier request path](P-001-three-tier-orders-on-aws.md)
