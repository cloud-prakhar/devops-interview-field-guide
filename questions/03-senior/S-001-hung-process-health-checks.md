# S-001 · Detect, route around and replace a hung web process

> “The web process hangs, but the EC2 instance is still running. How would your AWS design detect that, keep serving users and replace the failed capacity?”

**ID:** S-001 · **Band:** Senior · **Technology:** AWS · **Style:** Architecture · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Architecture, Performance · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You separate **routing** (the load balancer stops sending traffic to the bad target) from **replacement** (Auto Scaling terminates and relaunches it). You know these are two different health signals, and that Auto Scaling ignores load-balancer health unless you turn it on.
- You design the **health check itself**: what it exercises, its timing, the grace period. You calculate detection time from the settings rather than saying “a few seconds”.
- You think past the single failure: a **shared dependency** that makes every check fail at once, session state lost on replacement, enough spare capacity, and a **controlled test** that proves the design.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“EC2 status checks only see the hypervisor and the operating system, so a hung process passes them. Detection has to come from the application path.

I'd give the ALB target group a health check on `/healthz` that's served by the *same worker pool* as real requests. If the process hangs, the check times out. With a 10-second interval, 5-second timeout and an unhealthy threshold of 2, the ALB stops routing new requests to that instance within roughly 20 to 30 seconds. The other healthy targets keep serving users.

That only stops routing. To replace the instance, I'd set the Auto Scaling group's health check type to include ELB. By default Auto Scaling ignores load-balancer health. Then the group marks the instance unhealthy, terminates it and launches a new one. The health check grace period should match real boot time, so new instances aren't killed while starting.

I'd keep `/healthz` shallow but real. It proves the process can serve, but it doesn't call the database. If it did, one database blip would mark *every* target unhealthy. The ALB would then fail open and Auto Scaling would start churning the whole fleet.

Sessions live in ElastiCache or DynamoDB, not on the instance, so replacement doesn't log anyone out. Each Availability Zone keeps enough headroom to absorb one lost instance. Finally, I'd prove it in a game day: freeze the process on one instance with `SIGSTOP` and measure detection, error count and replacement time.”

</details>

## How it works and why

### Two control loops, two signals

| Loop | Who acts | Signal it uses | What it does | What it does *not* do |
| --- | --- | --- | --- | --- |
| Routing | Application Load Balancer | Target group health checks | Stops sending **new** requests to unhealthy targets | Terminate or fix the instance |
| Replacement | EC2 Auto Scaling | EC2 status checks by default; ELB health only if enabled | Terminates unhealthy instances and launches replacements | Route traffic |

AWS documents that Auto Scaling **ignores Elastic Load Balancing health check results by default**. Without enabling them, the hung instance sits in the group forever. It is out of rotation and wastes capacity, and nobody notices until a second failure. That is the single most common gap in this design.

### Detection time is arithmetic

ALB target-group defaults for instance targets are: interval 30 s, timeout 5 s, unhealthy threshold 2, healthy threshold 5. A target is marked unhealthy after the threshold number of consecutive failures:

- Defaults: about 2 × 30 s = **~60 s** before routing stops (worst case a little more, depending on where in the interval the hang began).
- Tuned (interval 10 s, threshold 2): about **~20–25 s**.
- The re-entry side matters too. With a healthy threshold of 5 at a 10 s interval, a new instance needs ~50 s of passing checks before it receives traffic.

Faster checks cut detection time but add probe load and the risk of flapping on a brief garbage-collection pause. 10 s / 2 is a reasonable start for a web tier.

### What happens to requests during the window

Requests already sent to the hung target wait. The ALB's default idle timeout is 60 s, and clients usually see a `504` for those requests. New requests keep landing on the hung target until it is marked unhealthy. So the user-visible error budget burned is roughly *(share of traffic on that target) × (detection time)*. Example: 6 targets, ~1/6 of 300 req/s = 50 req/s for ~25 s gives **~1,250 failed or slow requests**. That number is why the tuning matters. Make the application's own request timeout shorter than the ALB's, so stuck work is abandoned rather than piling up.

### Replacement mechanics

With ELB health enabled on the group, the unhealthy target becomes an unhealthy instance. Auto Scaling terminates it and launches a new one from the launch template. Two settings matter:

- **Health check grace period.** Time after an instance reaches `InService` during which Auto Scaling won't act on failed health checks. AWS notes the console default is 300 s, but the CLI/SDK default is **0** (turned off). Infrastructure-as-code users must set it explicitly. Too short and booting instances get killed in a loop. Too long and real failures linger.
- **Replacement pacing.** Auto Scaling replaces unhealthy instances gradually. It replaces up to 10% of desired capacity at a time by default (one at a time for small groups), and it may throttle when *all* instances are reported unhealthy. This protects you from mass termination caused by a bad health check, but it also means recovery from a fleet-wide problem is slow by design.

Deregistration delay (default 300 s) lets in-flight requests finish on a *draining* target. A hung target will not finish them, so a shorter delay (for example 30 s) speeds up termination without hurting healthy scale-in much.

### Shared dependency failures: the trap

If `/healthz` checks the database and the database fails over, **every** target fails at once. The ALB documentation says that when all targets in a target group are unhealthy, the load balancer **fails open** and routes to all of them anyway. Meanwhile, Auto Scaling may start replacing healthy instances that were never broken. So:

- Load-balancer health check = “can this process serve a request?” (shallow, local, fast).
- Dependency health = separate metrics and alarms. The application degrades gracefully, for example by serving cached catalogue pages and queuing orders.
- If one instance's *own* connection to a dependency is broken, for example a stuck connection pool, catch that with a per-instance metric and a custom health action, not a fleet-wide probe.

### Session state and spare capacity

Replacement destroys anything stored on the instance. Keep sessions and carts in ElastiCache or DynamoDB, and keep uploads in S3. Sticky sessions are fine for cache locality but not as the only copy of state.

Capacity: with 6 instances across 3 Availability Zones (AZs) at 60% CPU at peak, losing one instance pushes the remaining 5 to about 72%. That is acceptable if your scaling and latency targets hold at 72%. Losing a *zone* (2 instances) pushes 4 instances to 90%, which probably isn't. Sizing for zone loss is a separate decision (see related questions).

### A newer alternative signal

EC2 now offers **application status checks**, which probe HTTP/HTTPS responses on the instance. When they are attached to an Auto Scaling group and report *impaired*, Auto Scaling replaces the instance without other group configuration. They are managed in EC2. Treat them as an additional replacement signal; they don't change ALB routing.

### Diagrams

How to read the first diagram: solid arrows carry user requests, dotted arrows carry health information. The amber box is the control loop that replaces capacity. A new target only counts as healthy after it passes the healthy threshold. Warm-up alone does not prove readiness.

```mermaid
flowchart TD
  Client["Client"] -->|HTTPS| LB["Application Load Balancer"]
  LB -->|Routes requests| A["Healthy target, zone a"]
  LB -->|Routes requests| D["Healthy target, zone c"]
  LB -.->|"/healthz times out twice"| B["Hung target, zone b<br/>EC2 status checks still pass"]
  LB -.->|Target health status| ASG["Auto Scaling group<br/>health check type includes ELB"]
  ASG -->|Terminates and relaunches| C["New target warming up<br/>no traffic until healthy threshold"]
  LB -.->|Probes new target| C
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef control fill:#fef3c7,stroke:#d97706,color:#78350f
  class Client,LB edge
  class A,C,D good
  class B bad
  class ASG control
```

The sequence reads top to bottom over time. Each coloured box is a different owner of the recovery: the load balancer, Auto Scaling, and the new instance.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Load balancer
  participant L as ALB
  end
  box rgb(254,226,226) Failed capacity
  participant H as Hung instance
  end
  box rgb(254,243,199) Control plane
  participant G as Auto Scaling group
  end
  box rgb(220,252,231) Replacement
  participant N as New instance
  end
  L->>H: Health check at t=0s
  Note over H: Process frozen, no reply in 5s
  L->>H: Health check at t=10s, times out again
  L->>L: Mark target unhealthy, stop new requests (about 20-25s)
  G->>L: Read target health (ELB checks enabled)
  G->>H: Mark unhealthy, terminate
  G->>N: Launch from launch template
  Note over N: Grace period covers boot and app start
  L->>N: Health checks pass 5 times in a row
  L->>N: Route traffic
```

## Worked example

**Configuration excerpt (Terraform, AWS provider 6.x).** Values reflect the reasoning above, and the names are placeholders.

```hcl
resource "aws_lb_target_group" "web" {
  name                 = "web"
  port                 = 8080
  protocol             = "HTTP"
  vpc_id               = var.vpc_id
  deregistration_delay = 30            # hung targets will not drain anyway
  health_check {
    path                = "/healthz"   # served by the app worker pool, no DB call
    interval            = 10
    timeout             = 5
    unhealthy_threshold = 2
    healthy_threshold   = 3
    matcher             = "200"
  }
}

resource "aws_autoscaling_group" "web" {
  name                      = "web"
  min_size                  = 6
  max_size                  = 12
  vpc_zone_identifier       = var.private_app_subnet_ids   # three AZs
  target_group_arns         = [aws_lb_target_group.web.arn]
  health_check_type         = "ELB"    # include load balancer health, not just EC2 status
  health_check_grace_period = 180      # measured boot + app start was ~120 s
  launch_template {
    id      = aws_launch_template.web.id
    version = "$Latest"
  }
}
```

**Controlled failure test (game day).** Run it in a staging environment that mirrors production first. Agree abort criteria in advance, for example ALB 5xx above 2% for 2 minutes. AWS Fault Injection Service (FIS) can run this as a managed experiment with stop conditions. A manual version uses Systems Manager Run Command:

```bash
# Freeze (not kill) the web process on ONE instance: the instance and its EC2 status checks stay healthy.
aws ssm send-command --instance-ids i-0abc123example --document-name AWS-RunShellScript \
  --parameters 'commands=["sudo pkill -STOP -f gunicorn"]' --comment "game day S-001"

# Watch routing removal and replacement
aws elbv2 describe-target-health --target-group-arn "$TG_ARN" \
  --query 'TargetHealthDescriptions[].[Target.Id,TargetHealth.State,TargetHealth.Reason]' --output table
aws autoscaling describe-scaling-activities --auto-scaling-group-name web --max-items 3 \
  --query 'Activities[].[StartTime,StatusCode,Description]' --output table
```

**Illustrative observations to record:**

| Measure | Expected | Observed |
| --- | --- | --- |
| Time to `unhealthy` in target group | ≤ 25 s | 22 s |
| Failed/slow requests during window | ≈ traffic share × detection time | 1,100 |
| Time to ASG termination after unhealthy | < 1 min | 35 s |
| Time until replacement serves traffic | grace + healthy threshold | 3 min 10 s |
| p99 latency on remaining targets | within SLO | +40 ms |

**What can go wrong.** `health_check_type` left as `EC2`: the target goes unhealthy, but the instance is never replaced. `health_check_grace_period` left at 0 from code: new instances are killed before they boot (a crash loop). Health endpoint served by nginx rather than the app: nginx answers `200` while the app is frozen, so nothing is detected.

## What changes if…

**Follow-up:** “Ten minutes later, the database has a 90-second failover, and your health check *does* call the database. Walk me through what happens.”

<details>
<summary>Worked answer</summary>

Every target's `/healthz` fails together. After two intervals all targets are unhealthy, and the ALB fails open: it sends traffic to all targets regardless of health. Users get errors from the application rather than an immediate `503`, which is arguably no worse. Meanwhile, Auto Scaling begins marking instances unhealthy and replacing them. It is throttled, but it is still terminating perfectly good capacity and adding boot time. When the database returns after about 90 s, you now have fewer warm instances, and some are still in the grace period. So recovery takes longer than the original failure.

Fix: make the load-balancer and Auto Scaling health check shallow, and report dependency health through metrics, alarms and graceful degradation. If you need dependency-aware routing, do it at a higher level, for example failing over at DNS or between regions on a broader signal, with an operator in the loop.

**Common mistake:** believing a “deep” health check is always more accurate. It is more accurate *per instance* but correlated across all instances. Correlated health signals turn a dependency incident into a fleet replacement event.

</details>

## Practice and references

**Exercise:** Your target group uses defaults (30 s interval, 5 s timeout, unhealthy 2, healthy 5). The group has 4 instances serving 400 req/s evenly. One process hangs. Estimate (a) the time until routing stops, (b) the requests affected, and (c) the time until a replacement receives traffic if boot plus start takes 150 s and the grace period is 180 s.

<details>
<summary>Answer key</summary>

(a) About 2 × 30 = 60 s, up to ~65 s depending on timing.
(b) 400 / 4 = 100 req/s on the hung target, × ~60 s ≈ **6,000** failed or slow requests. Halving the interval roughly halves this.
(c) The ASG notices after the target is unhealthy (~60 s), then terminates and launches (~tens of seconds). The new instance boots in 150 s and must pass 5 checks × 30 s = 150 s before receiving traffic. In total, roughly 6–7 minutes before full capacity returns. The grace period (180 s) only stops Auto Scaling from acting on failures. It does not delay the ALB's own healthy-threshold checks.

</details>

**References**

- Official: [Health checks for Application Load Balancer target groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html) — Reading goal: note the default interval, timeout and thresholds, and the fail-open behaviour when all targets are unhealthy.
- Official: [About the health checks for your Auto Scaling group](https://docs.aws.amazon.com/autoscaling/ec2/userguide/health-checks-overview.html) — Reading goal: confirm that ELB health is ignored by default, the 10% replacement pacing and application status checks.
- Official: [Set the health check grace period](https://docs.aws.amazon.com/autoscaling/ec2/userguide/health-check-grace-period.html) — Reading goal: see why the console default (300 s) and the API default (0) differ.
- Study: [Google SRE book — Handling Overload](https://sre.google/sre-book/handling-overload/) — Reading goal: connect per-instance health and graceful degradation to why correlated failures need a different response.

**Related:** [P-001 three-tier request path](../02-practitioner/P-001-three-tier-orders-on-aws.md)
