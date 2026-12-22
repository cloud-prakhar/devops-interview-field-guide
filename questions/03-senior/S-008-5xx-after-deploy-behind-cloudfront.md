# S-008 · 5xx errors after a deploy behind CloudFront and an ALB: how do you lead it?

> “Ten minutes after a deploy, customers report intermittent errors. CloudFront shows a 2% 5xx rate, but the application logs look clean. You're the senior on call. Walk me through how you run this incident and find the cause.”

**ID:** S-008 · **Band:** Senior · **Technology:** AWS · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability, Networking, Performance · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You **lead**: declare an incident, assign roles, and **mitigate before you diagnose**. A deploy that correlates with errors gets rolled back first.
- You **locate the layer** that generates the error: CloudFront's metrics, then the Application Load Balancer (ALB) metrics that separate errors the **load balancer** generated from errors the **targets** returned.
- You recognise the signature of **“ELB 502, target 5xx flat, app logs clean”**: the target closed a connection the ALB was about to use. A common cause is a **keep-alive timeout on the target shorter than the ALB idle timeout**.
- You finish with a blameless review and a guardrail, such as canary analysis on ELB 5xx, so it can't ship again.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, leadership. I declare an incident, take incident command, and ask one engineer to own operations and another to post updates every 15 minutes. The deploy is the obvious suspect, so the first action is to roll it back, without waiting for a root cause. If errors stop, customers are safe and we can investigate calmly.

Then I locate the layer. CloudFront's `5xxErrorRate` tells me customers see it. At the ALB I compare `HTTPCode_ELB_5XX_Count`, which only counts errors the load balancer generated, with `HTTPCode_Target_5XX_Count`, which counts errors our app returned. Clean app logs plus a rising ELB 502 count says the app never saw those requests.

AWS's troubleshooting guide lists causes for an ALB 502, including the target closing the connection while the load balancer had a request outstanding, and it says to check whether the target's keep-alive is shorter than the load balancer's idle timeout. If the deploy changed the server runtime and its keep-alive default dropped to a few seconds, the ALB, with a 60-second idle timeout by default, reuses connections the app has already closed. That fits ‘intermittent’ exactly.

The fix is to set the app's keep-alive above the ALB idle timeout, then redeploy through a canary that watches ELB 5xx, not only app errors.”

</details>

## How it works and why

**Run the incident, then the investigation.** Google's SRE book chapter on managing incidents separates roles so that one person isn't doing everything:
- the **incident commander** holds the overall state and assigns work;
- **operations** is the only group changing the system;
- **communication** sends regular updates;
- **planning** handles longer-running work, such as tracking follow-ups.

Rolling back first is a mitigation decision: you can investigate the bad version in staging afterwards.

**Find who generated the 5xx.** There are three hops, and each has its own metrics:

| Hop | Metric | What it tells you |
| --- | --- | --- |
| CloudFront to viewer | `5xxErrorRate`, `502ErrorRate` (with additional metrics) | Percentage of viewer requests that got a 5xx; customers are affected |
| CloudFront to origin | `OriginLatency` (with additional metrics) | Time to first byte from the origin; slow or failing origin |
| ALB itself | `HTTPCode_ELB_5XX_Count`, `HTTPCode_ELB_502_Count` | Errors generated **by the load balancer**; they don't include target responses |
| ALB targets | `HTTPCode_Target_5XX_Count` | Errors returned **by your application**; they don't include errors the ALB generated |

CloudFront's `5xxErrorRate` is a standard metric. `OriginLatency` and the per-code rates such as `502ErrorRate` need **additional metrics** to be turned on for the distribution, which has its own CloudWatch charge. Turn them on before you need them.

**Why a short target keep-alive causes 502s.** The ALB keeps connections to targets open and reuses them. If the target's server closes an idle connection after, say, 5 seconds, there is a race: the ALB sends a new request on a connection at the same moment the target closes it. The ALB gets a reset or FIN with a request outstanding, and returns 502 to the client. AWS's ALB troubleshooting page lists this case and says to check whether the target's keep-alive duration is shorter than the load balancer's idle timeout. By default, Elastic Load Balancing sets the idle timeout to **60 seconds**. The fix is to make the target's keep-alive **longer** than the ALB idle timeout, so the ALB always closes idle connections first.

Other 502 causes on the same page, which you rule out with evidence: the target sends a malformed response, a Lambda target returns an invalid response, or the target refuses the connection (for example, the process isn't listening yet). Deregistration delay and health checks during the deploy are also worth checking.

The sequence diagram shows the race. The pink box is the target side, where the connection closes too early.

```mermaid
sequenceDiagram
  autonumber
  participant V as Viewer
  participant CF as CloudFront
  participant ALB as ALB, idle timeout 60s
  box rgb(252,231,243) Target with 5s keep-alive
  participant T as App target
  end
  V->>CF: GET /cart
  CF->>ALB: Forward to origin
  ALB->>T: Request on reused connection
  T-->>ALB: 200 OK
  Note over ALB,T: Connection idle for 5 seconds
  T--)ALB: Target closes idle connection (FIN)
  ALB->>T: Next request sent on same connection at same moment
  T--)ALB: TCP reset, request never reaches the app
  ALB-->>CF: 502 generated by the load balancer
  CF-->>V: 502, counted in 5xxErrorRate
  Note over ALB,T: Fix: target keep-alive greater than 60s, so the ALB closes first
```

## Worked example

**Incident timeline** (illustrative):

| Time | Event |
| --- | --- |
| 14:00 | Deploy v2.31 completes (runtime upgrade) |
| 14:10 | Support tickets; CloudFront `5xxErrorRate` 2.1% |
| 14:12 | Incident declared; incident commander, operations lead and communications assigned |
| 14:14 | Rollback to v2.30 started |
| 14:21 | `5xxErrorRate` back to 0.02% baseline; status “mitigated” |
| 14:40 | Root cause confirmed in staging; fix prepared |

**Locate the layer** (read-only):

```bash
for m in HTTPCode_ELB_502_Count HTTPCode_Target_5XX_Count; do
  aws cloudwatch get-metric-statistics --namespace AWS/ApplicationELB --metric-name "$m" \
    --dimensions Name=LoadBalancer,Value=app/web/0123456789abcdef \
    --start-time 2026-12-22T13:50:00Z --end-time 2026-12-22T14:30:00Z \
    --period 300 --statistics Sum --query 'Datapoints[].[Timestamp,Sum]' --output text
done
```

Illustrative result:

| 5-minute window | `HTTPCode_ELB_502_Count` | `HTTPCode_Target_5XX_Count` |
| --- | --- | --- |
| 13:55 | 0 | 3 |
| 14:05 | 1,840 | 4 |
| 14:15 | 1,910 | 2 |
| 14:25 (after rollback) | 6 | 3 |

ELB 502s jump and target 5xx stays flat: the requests never reached the application. ALB access logs for those requests show `target_status_code` as `-`, meaning no response from the target.

**Confirm the cause** by comparing settings between versions (illustrative):

```bash
aws elbv2 describe-load-balancer-attributes --load-balancer-arn <alb-arn> \
  --query "Attributes[?Key=='idle_timeout.timeout_seconds']"
# [ { "Key": "idle_timeout.timeout_seconds", "Value": "60" } ]
# v2.30 server keep-alive: 75 s     v2.31 (new runtime default): 5 s
```

**Fix and guardrail:** set the server keep-alive to 75 seconds (above 60) in configuration, not by relying on a default. Add `HTTPCode_ELB_5XX_Count` per target group to the canary's automatic rollback conditions, because application error metrics can't see this class of failure.

## What changes if…

**Follow-up:** “Rollback didn't help. The errors continue at the same rate. What now?”

<details>
<summary>Worked answer</summary>

Then the deploy is probably a coincidence, or the deploy changed something rollback didn't undo, such as infrastructure, a security group, a CloudFront behaviour or a shared dependency. As incident commander I'd say so in the channel, widen the search, and assign people in parallel:
- one checks CloudFront versus ALB metrics to confirm which layer generates the errors;
- one checks recent changes from CloudTrail and the change calendar across all layers;
- one checks the targets: health-check flapping, CPU, memory, and connection counts.

If CloudFront reports 5xx but the ALB is clean, look at the CloudFront-to-origin hop: origin timeouts, TLS name mismatch on the origin, or a WAF rule. Keep the communications cadence even when there's no news, because silence makes stakeholders escalate.

**Common mistake:** the senior engineer diving into logs personally while nobody coordinates. Two people then change things at the same time and nobody updates customers. Assign roles first, even if that takes 60 seconds.

</details>

## Practice and references

**Exercise:** Locally, run a tiny HTTP server with a 2-second keep-alive behind a reverse proxy configured to reuse upstream connections for longer (for example, an nginx `upstream` block with `keepalive`). Send steady traffic with a short pause between requests, and count proxy-generated 502s. Then raise the server's keep-alive above the proxy's idle time and repeat.

<details>
<summary>Answer key</summary>

With the short server keep-alive you should see occasional 502s that appear in the proxy's error log (“upstream prematurely closed connection” or a reset) but never in the application log. After raising the server keep-alive above the proxy's idle timeout, the 502s disappear. If they don't appear in the first run, vary the pause around the 2-second mark: the race only happens when a request is sent just as the server closes the connection. Everything runs locally, so there's no cloud cost and nothing to tear down except the containers or processes.

</details>

**References**

- Official: [Troubleshoot your Application Load Balancers — HTTP 502](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-troubleshooting.html) — Reading goal: list the causes of load-balancer-generated 502s and the keep-alive check.
- Official: [CloudWatch metrics for your Application Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-cloudwatch-metrics.html) — Reading goal: tell `HTTPCode_ELB_*` and `HTTPCode_Target_*` metrics apart.
- Official: [Edit attributes for your Application Load Balancer](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-load-balancer-attributes.html) — Reading goal: find the default idle timeout and the client keepalive setting.
- Official: [Types of metrics for CloudFront](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/programming-cloudwatch-metrics.html) — Reading goal: learn which CloudFront metrics need additional metrics turned on.
- Study: [Google SRE book — Managing Incidents](https://sre.google/sre-book/managing-incidents/) — Reading goal: learn the incident roles and why only operations changes the system.

**Related:** [F-008 read an unhealthy target reason](../01-foundations/F-008-read-an-unhealthy-target-reason.md) · [S-001 hung process with health checks](S-001-hung-process-health-checks.md) · [P-005 Logs Insights latency and errors](../02-practitioner/P-005-logs-insights-latency-and-errors.md)
