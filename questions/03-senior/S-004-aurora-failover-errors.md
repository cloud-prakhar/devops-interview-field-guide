# S-004 · Why did errors last ten minutes after a 30-second Aurora failover?

> “Aurora failed over in about 30 seconds, but our Java service kept throwing database errors for ten minutes until we restarted it. What happened, and how do you make the next failover a 30-second blip?”

**ID:** S-004 · **Band:** Senior · **Technology:** AWS · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Databases, Reliability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You separate **database recovery time** from **application recovery time**. Aurora did its part; the client didn't follow.
- You name the likely culprits: **connection pools holding connections to the old writer**, which is now a reader and refuses writes, and **DNS caching** in the runtime keeping the old IP address for the cluster endpoint.
- You fix it in layers: a low DNS time to live (TTL), pool validation and maximum connection lifetime, retry with backoff on specific errors, and **RDS Proxy** to hide the switch.
- You prove the fix by **rehearsing a failover** and measuring the error window.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“AWS says a failover typically restores service in under 60 seconds, often under 30, so the database side behaved normally. Ten minutes means the application kept talking to the wrong instance.

Two things usually cause that. First, the pool: its connections were open to the old primary. After failover that instance comes back as a reader, so the connections are still alive but every write fails with a read-only error. A pool that only checks ‘is the socket open’ happily hands them out again. Second, DNS: the cluster endpoint is a DNS name that moves to the new writer. If the JVM caches lookups longer than the TTL, new connections still go to the old address. Restarting fixed both, which fits.

I'd confirm from the logs: were the errors ‘read-only’ errors, and what IP was the service connecting to? Then I'd fix it: set the JVM DNS cache TTL under 30 seconds as AWS recommends, give pooled connections a maximum lifetime and evict them on read-only errors, and retry idempotent operations with backoff. For the biggest gain, put RDS Proxy in front, because it keeps client connections open and moves them to the new writer itself. Then we trigger a failover in staging and measure.”

</details>

## How it works and why

**What Aurora does.** An Aurora cluster has one primary (writer) instance and optional Aurora Replicas. If the primary fails, Aurora promotes a replica. AWS's high-availability page says reads and writes fail with an exception during the switch, but that service is typically restored in **less than 60 seconds and often less than 30**. The **cluster endpoint** is a DNS name that always points at the current primary, so after failover it's updated to the new writer's address. The old primary, when it recovers, rejoins as a reader.

**Why the application doesn't follow.**

1. **Stale pooled connections.** A pool keeps TCP connections open for reuse. A connection opened to the old writer can survive the failover if that instance comes back as a reader. Writes on it fail with a read-only error (for MySQL-compatible engines, typically a message saying the server is running with the read-only option). A basic validation query like `SELECT 1` *succeeds* on a reader, so the pool considers the connection healthy.
2. **DNS caching.** If a client caches DNS longer than the record's TTL, new connections resolve the cluster endpoint to the *old* IP. AWS's Aurora best practices recommend a TTL **under 30 seconds** if the client caches DNS. On the JVM the setting is the security property `networkaddress.cache.ttl`, and AWS's SDK guide notes it is a *security* property, not a system property, so `-D` on the command line doesn't set it.
3. **No retry, or retry storms.** Without retry, one failed write fails the user request. With unbounded retry and no backoff, every instance hammers the new writer the moment it accepts connections.

**What RDS Proxy changes.** RDS Proxy sits between the application and the database. AWS documents that during failover the proxy connects to the new primary **without dropping idle application connections**, and that clients connecting through it aren't affected by DNS propagation delays, local DNS caching, or uncertainty about which instance is the writer.

The sequence diagram shows the bad path and where each fix applies.

```mermaid
sequenceDiagram
  autonumber
  box rgb(219,234,254) Client side
  participant App as Java service pool
  participant DNS as Cluster endpoint DNS
  end
  box rgb(254,226,226) Failure window
  participant Old as Old writer, now reader
  end
  box rgb(220,252,231) Healthy path
  participant New as New writer
  end
  App->>Old: Pooled connection, INSERT
  Note over Old,New: Failover, about 30 seconds
  DNS-->>App: Record now points to New writer
  App->>Old: Reused pooled connection, INSERT
  Old-->>App: Error: read-only
  App->>DNS: New connection, but JVM cache returns old IP
  App->>Old: Connects to old address again
  Note over App: Fixes: max lifetime, evict on read-only error, DNS TTL under 30s, or RDS Proxy
  App->>New: After fixes, INSERT succeeds
```

## Worked example

**Confirm the cause from evidence** (illustrative log lines):

```text
10:02:11 failover event: promoted instance orders-db-2
10:02:41 ERROR SQLException: The MySQL server is running with the --read-only option
10:09:58 ERROR SQLException: The MySQL server is running with the --read-only option
10:12:03 service restarted, errors stop
```

Check the events and endpoint from the command line (read-only):

```bash
aws rds describe-events --source-type db-cluster --source-identifier orders-db --duration 60
aws rds describe-db-clusters --db-cluster-identifier orders-db \
  --query 'DBClusters[0].DBClusterMembers[].[DBInstanceIdentifier,IsClusterWriter]'
dig +short orders-db.cluster-abc123example.eu-west-1.rds.amazonaws.com
```

**Fixes, smallest first:**

| Layer | Change | Effect |
| --- | --- | --- |
| JVM DNS | `java.security.Security.setProperty("networkaddress.cache.ttl", "10")` at start-up | New connections find the new writer within seconds |
| Pool | Maximum connection lifetime of a few minutes; evict a connection on a read-only error | Stale connections can't live for long |
| Code | Retry idempotent writes with exponential backoff and jitter, at most 3 attempts | Users ride through the switch |
| Architecture | RDS Proxy endpoint | Application connections survive failover without reconnecting |

**Rehearse** in staging with production-like load, and measure the error window:

```bash
aws rds failover-db-cluster --db-cluster-identifier orders-db-staging
```

| Measure | Before fixes (illustrative) | After fixes (illustrative) |
| --- | --- | --- |
| First failed request to last failed request | 9 min 47 s | 34 s |
| Failed writes | 18,200 | 310 (retried, 0 user-visible) |

## What changes if…

**Follow-up:** “The team wants to send reads to the reader endpoint to save writer capacity. What new failure modes appear?”

<details>
<summary>Worked answer</summary>

Two. First, **replica lag**: Aurora replicas share the cluster's storage but can still trail the writer (AWS says usually well under 100 milliseconds, more under heavy write load), so a user who writes then immediately reads may not see their own change. Send read-your-own-write traffic to the writer, or accept the staleness explicitly per query. Second, during failover a reader is **promoted**, so for a moment the reader endpoint has fewer instances, and those that remain carry more load. Size the readers so the remaining ones can handle the read traffic, which is the same zone-loss arithmetic as S-002. Also use a separate pool per endpoint so a writer problem doesn't starve reads.

**Common mistake:** “fixing” it by restarting the service from an alarm. That hides the bug, extends every failover to however long the restart takes, and the restart itself can overload the new writer with simultaneous connections.

</details>

## Practice and references

**Exercise:** In a non-production Aurora cluster (this costs money while it runs; delete it afterwards) or with a local MySQL primary and replica in containers, run a small script that inserts a row every 200 ms through a connection pool. Trigger a failover and record the error window. Then apply max lifetime and a 10-second DNS TTL and repeat.

<details>
<summary>Answer key</summary>

Expect the first run to show errors that last until the pool recycles or the process restarts, and the second run to show errors only for roughly the failover time plus one DNS TTL. If errors persist after the fix, check that the TTL setting was applied before the first lookup (it must be set at start-up) and that the pool really evicts on read-only errors. Teardown: `aws rds delete-db-instance` for each instance, then `aws rds delete-db-cluster --skip-final-snapshot` for a disposable cluster.

</details>

**References**

- Official: [High availability for Amazon Aurora](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Concepts.AuroraHighAvailability.html) — Reading goal: note the typical failover times and the advice on replicas across zones.
- Official: [Best practices with Amazon Aurora](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.BestPractices.html) — Reading goal: find the DNS TTL recommendation and why it exists.
- Official: [Amazon Aurora endpoint connections](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Aurora.Overview.Endpoints.html) — Reading goal: learn what the cluster, reader and instance endpoints point to.
- Official: [RDS Proxy concepts and terminology](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/rds-proxy.howitworks.html) — Reading goal: understand how the proxy handles failover for idle and active connections.
- Study: [Set the JVM TTL for DNS name lookups](https://docs.aws.amazon.com/sdk-for-java/latest/developer-guide/jvm-ttl-dns.html) — Reading goal: learn the correct way to set the JVM DNS cache TTL.

**Related:** [P-002 RDS connection exhaustion](../02-practitioner/P-002-rds-connection-exhaustion.md) · [S-002 capacity for zone loss](S-002-capacity-for-zone-loss.md)
