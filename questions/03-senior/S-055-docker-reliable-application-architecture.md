# S-055 · Design a containerised application that survives a host failure and a deploy

> “Our order system is four containers on one big Docker host: an API, a worker, Redis and PostgreSQL, all with `restart: always`. Last month the host died and we were down for three hours. The business wants 99.9% availability and deploys during the day without errors. We're six engineers with no Kubernetes experience. Design it, and tell me what you'd deliberately not do.”

**ID:** S-055 · **Band:** Senior · **Technology:** Docker · **Style:** Architecture · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Architecture, Reliability, Databases · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **A restart policy isn't high availability.** It covers a crashed process, not a dead host.
- **You separate stateless from stateful,** and move state off the container hosts first.
- **You size for the loss of one host,** with numbers.
- **Graceful shutdown is part of the design:** SIGTERM, draining and jobs that are safe to repeat.
- **The platform fits the team.** You give a reason for the choice, and say when you'd revisit it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“99.9% allows about 43 minutes of downtime a month, so a three-hour rebuild breaks it for four months. `restart: always` helps when a process crashes. When the host is gone, nothing is left to restart it.

I'd start with the state, because that's what made recovery slow. PostgreSQL moves to a managed service with a standby in another zone and point-in-time recovery. Six engineers shouldn't be operating database failover. For Redis, I need to know what's in it. If it's only a cache, losing it should mean slower, not broken. If it's the job queue, it holds orders, so it needs durable, replicated storage too, or I'd use a managed queue.

Then the API and the worker are stateless. I'd run at least two of each, across two or more zones, behind a load balancer with a readiness check. And I'd size it so that the remaining hosts can carry peak load after losing one.

For the platform, I'd use a managed container service, such as Amazon ECS on Fargate, Cloud Run or Azure Container Apps. It replaces failed containers and does rolling updates, without a cluster to run ourselves. I wouldn't introduce Kubernetes for four services and a team with no experience. I'd revisit that if we had dozens of services or needs the managed service can't meet.

For deploys without errors: start new containers, wait until they're ready, take old ones out of the load balancer, send SIGTERM, let them finish, then stop. And workers must be idempotent, because a job can be interrupted and run again.

Then I'd test it: kill a host at midday, in staging first, and measure.”

</details>

## How it works and why

**What fails, and what covers it.**

| Failure | Restart policy on one host | This design |
| --- | --- | --- |
| Process crashes | Restarted in seconds | Same, and the other copies keep serving |
| Process hangs | Not noticed | Readiness fails, traffic stops, it's replaced |
| Host or zone lost | **Total outage** | Remaining copies carry the load |
| Bad release | Total outage | Rollout stops when the new version isn't ready |
| Database host lost | Total outage, possible data loss | Standby takes over; clients reconnect |
| Data deleted by mistake | Data loss | Point-in-time recovery |

**The design.** Green is stateless and replaceable, amber holds state, red is what happens on failure.

```mermaid
flowchart TB
  U["Clients"] -->|"HTTPS"| LB["Load balancer<br/>readiness checks, two zones"]
  subgraph ZA["Zone A"]
    A1["api x2"]
    W1["worker x1"]
  end
  subgraph ZB["Zone B"]
    A2["api x2"]
    W2["worker x1"]
  end
  LB -->|"only to ready copies"| A1
  LB -->|"only to ready copies"| A2
  A1 -->|"write order + job"| DB[("Managed PostgreSQL<br/>primary, zone A")]
  A2 -->|"write order + job"| DB
  DB -->|"synchronous copy"| SB[("Standby, zone B")]
  A1 -->|"enqueue"| Q[("Durable queue")]
  A2 -->|"enqueue"| Q
  Q -->|"at-least-once delivery"| W1
  Q -->|"at-least-once delivery"| W2
  A1 -.->|"cache miss is only slower"| CA["Cache"]
  ZA -.->|"zone lost: B carries peak,<br/>standby becomes primary"| ZB
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef app fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef data fill:#fef3c7,stroke:#d97706,color:#78350f
  class U,LB edge
  class A1,A2,W1,W2 app
  class DB,SB,Q,CA data
  linkStyle 11 stroke:#dc2626,stroke-width:2px
```

**Sizing for one failure.** Say peak is 600 requests per second, and one API container handles 200 at the target latency (from a load test).

- For peak alone: 600 / 200 = 3 containers.
- After losing a zone, the *remaining* zone needs 3. So 3 + 3 = **6 containers in two zones**, 50% busy at peak.
- With three zones: any two must provide 3, so 2 + 2 + 2 = 6 leaves 4 after a loss. That's a third more than needed.
- The diagram's 2 + 2 is enough only up to 400 requests per second at peak. Measure before choosing.

**The deploy sequence.**

1. Start new copies from the tested digest.
2. Wait for readiness, which checks what the app itself needs to serve.
3. Take an old copy out of the load balancer.
4. Send SIGTERM. The app stops accepting connections and finishes what it's doing.
5. After the grace period, SIGKILL. The grace period must be longer than your slowest normal request.

**Data changes need the same care.** During the rollout, two versions use one database. Use the expand-and-contract approach: add, migrate, then remove in a later release.

**Alternatives and why not.**

| Option | Good | Why not here |
| --- | --- | --- |
| Second host with Compose, manual failover | Simple, cheap | A person at 3 a.m.; hard to reach 99.9% |
| Docker Swarm on three hosts | Familiar Compose files, rolling updates | You still run the hosts, storage and load balancing; a smaller ecosystem |
| **Managed container service** | Health replacement, rollouts, no cluster to run | Some provider lock-in |
| Kubernetes | Most flexible, largest ecosystem | Too much to operate and learn for six people and four services |

## Worked example

**Does graceful shutdown really matter?** Real test on Docker Engine 29.1.3: nginx in front of two API containers, 20 clients sending POST requests that take 0.3 seconds each. Two seconds in, I ran `docker stop` on one API container.

| API version | `docker stop` took | Exit code | Responses |
| --- | ---: | ---: | --- |
| Ignores SIGTERM | 10.4 s | 137 | 845 × `200`, **9 × `502`** |
| Finishes current work on SIGTERM | 0.5 s | 0 | 539 × `200`, **0 errors** |

Nine customers' orders failed in one stop of one container. With twenty containers and several deploys a day, that uses up the error budget. The total in the second row is lower because one copy left right away, and the other had to do the work alone, a reminder to start the new one *before* stopping the old.

The handler is small:

```python
class Server(ThreadingHTTPServer):
    daemon_threads = False          # server_close() waits for requests in progress

srv = Server(("", 8000), Handler)
signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown).start())
srv.serve_forever()                 # returns after shutdown()
srv.server_close()                  # wait for running requests, then exit 0
```

nginx could safely retry requests it had never managed to send. It didn't repeat the POST requests cut off halfway, because that could have created an order twice. That's why the API should also accept an idempotency key, so clients can retry.

**How I'd phase it, with an exit check for each step:**

| Phase | Change | Done when |
| --- | --- | --- |
| 1 | Database to a managed service | A restore test meets the recovery time target |
| 2 | Durable queue, idempotent worker | The same job sent twice creates one order |
| 3 | SIGTERM handling, readiness endpoint | A stop under load gives zero errors |
| 4 | Two or more zones on the managed service | Removing a zone in staging keeps errors under 0.1% |
| 5 | Turn off the old host | Two weeks without using it |

Phases 1 to 3 help even if phase 4 is delayed.

## What changes if…

**Follow-up:** “Finance says no managed database this year. PostgreSQL has to run in containers on our own three hosts. What changes?”

<details>
<summary>Worked answer</summary>

It's possible, but we're taking on the hard part, so I'd say clearly what it costs:

- **One writer, with replication.** Run a primary and a standby on different hosts, with local volumes. Never point two PostgreSQL containers at the same data directory.
- **Failover needs a vote.** Automatic failover needs a proven tool and three voting members, so that a network split doesn't create two primaries. Without that, I'd choose documented manual failover, and accept longer outages.
- **Backups leave the hosts,** with continuous archiving of the write-ahead log, and restore tests every month.
- **Pin and separate:** a fixed version, dedicated disks, and no other heavy containers on the same host.
- **Restate the promise.** With manual failover, one night-time incident can use up the monthly 43 minutes. I'd put that in writing, next to the price of the managed service and the engineering time.

**Common mistake:** putting the database volume on a shared network file system so “any host can start it”. That can work with proper fencing, but without it, two instances may write to the same files and corrupt them.

</details>

## Practice and references

**Exercise:** Your readiness endpoint checks the database, the queue and a third-party payment API. The payment API goes down for ten minutes. What happens to your service, and how do you change the check?

<details>
<summary>Answer key</summary>

Every copy becomes “not ready” at the same time, so the load balancer has nowhere to send traffic. A partial problem (no payments) becomes a full outage, including pages that don't need payments.

Readiness should answer, “can *this copy* do useful work better than another copy?” A shared dependency that's down for everyone doesn't get better by removing copies. So:
- Leave the payment API out. Handle its failure in the application, with a timeout, a circuit breaker, and a clear message or a queued retry.
- Be careful with the database too. Many teams check it only at start-up.
- Report dependency health as a metric with an alert, separate from readiness.

Many load balancers send traffic to all targets when every one is unhealthy, but don't design around that.

</details>

**References**

- Official: [Start containers automatically](https://docs.docker.com/engine/containers/start-containers-automatically/) — Reading goal: see what restart policies cover, and notice what they don't.
- Official: [docker container stop](https://docs.docker.com/reference/cli/docker/container/stop/) — Reading goal: understand the signal and the timeout your design depends on.
- Official: [Deploy services to a swarm](https://docs.docker.com/engine/swarm/services/) — Reading goal: compare its rolling-update and rollback settings with your platform's.
- Official: [Google SRE book: Embracing risk](https://sre.google/sre-book/embracing-risk/) — Reading goal: connect an availability target with its cost.
- Study: [The Twelve-Factor App](https://12factor.net/) — Reading goal: read the factors on processes, backing services and disposability, and check your own service against them.

**Related:** [P-053 Compose for several containers](../02-practitioner/P-053-docker-compose-multi-container-startup.md) · [S-001 replace a hung process](S-001-hung-process-health-checks.md) · [S-002 capacity for a zone loss](S-002-capacity-for-zone-loss.md) · [P-008 a queue and worker design](../02-practitioner/P-008-sqs-lambda-order-pipeline-review.md)
