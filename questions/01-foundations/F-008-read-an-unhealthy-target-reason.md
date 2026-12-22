# F-008 · Why is my load balancer target unhealthy?

> “You registered a new EC2 instance with an Application Load Balancer, but it stays ‘unhealthy’ and never gets traffic. How do you find out why?”

**ID:** F-008 · **Band:** Foundations · **Technology:** AWS · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Reliability, Networking · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You **read the health reason code** first, rather than guessing. You know codes starting with `Elb.` come from the load balancer side and codes starting with `Target.` from the target side.
- You map each common code to a **specific, checkable cause**: wrong status code or path, a security group blocking the load balancer, the app not listening, or an Availability Zone not enabled.
- You compare the health check's settings with what the application actually does, and you **verify the fix** by watching the state change to `healthy`.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd look at the target's health state and reason code, either in the console's Targets tab or with `aws elbv2 describe-target-health`. The reason code tells me where to look.

- `Target.ResponseCodeMismatch`: the app answered, but not with the expected code. Often the health check path is `/` and the app redirects to a login page with a 302. I'd point the check at a real health endpoint or adjust the success codes.
- `Target.Timeout`: the check got no answer in time. Usually the instance's security group doesn't allow the load balancer's security group on the traffic port, or the port is wrong.
- `Target.FailedHealthChecks`: often connection refused, meaning the app isn't listening on that port.
- `Target.NotInUse`: the instance is in an Availability Zone that isn't enabled on the load balancer.
- `Elb.InitialHealthChecking`: I just wait for the healthy threshold.

After the fix I'd watch the state turn `healthy` and confirm requests reach the instance in its access log.”

</details>

## How it works and why

**How the check works.** Every `HealthCheckIntervalSeconds`, the Application Load Balancer (ALB) sends a request to each registered target. It uses the target group's protocol, port and path, and expects a status code in the `Matcher` range (default `200` for HTTP). No response within `HealthCheckTimeoutSeconds` counts as a failure. A target becomes `unhealthy` after `UnhealthyThresholdCount` consecutive failures, and `healthy` again after `HealthyThresholdCount` consecutive successes. For instance targets, the defaults are a 30-second interval, a 5-second timeout, an unhealthy threshold of 2 and a healthy threshold of 5. So a fixed target can take about 2½ minutes to turn healthy.

**Reading the state and reason code.** AWS documents these states and their reason codes:

| State | Common reason code | What it usually means | Check |
| --- | --- | --- | --- |
| `initial` | `Elb.InitialHealthChecking` / `Elb.RegistrationInProgress` | Still collecting results | Wait one or two intervals |
| `unhealthy` | `Target.ResponseCodeMismatch` | App replied with a code outside the matcher, such as 301, 302, 404 or 500 | `curl -i` the health path on the instance |
| `unhealthy` | `Target.Timeout` | No reply within the timeout | Security group allows the ALB's group on the target port? Right port? App slow? |
| `unhealthy` | `Target.FailedHealthChecks` | Connection failed, such as refused | `ss -ltnp`: is the app listening on that port? |
| `unused` | `Target.NotInUse` / `Target.NotRegistered` | AZ not enabled on the ALB, or target group not used by a listener rule | ALB subnets and listener rules |
| `unused` | `Target.InvalidState` | Instance stopped or terminated | Instance state |
| `draining` | `Target.DeregistrationInProgress` | Being removed | Expected during deployments |

**Why the security group is so often the cause.** Health checks come *from the load balancer's network interfaces*, not from the internet. If the instance's security group allows port 8080 only from your office IP, real users (through the ALB) and health checks both fail. The clean rule is inbound on the target port **from the ALB's security group**.

**A health check is a contract.** The path should be cheap and local, served by the application itself, and return 200 only when the process can serve requests. Pointing it at `/` often fails, because `/` may redirect to HTTPS or to a login page.

**One subtlety when *all* targets are unhealthy.** The ALB *fails open*. If every target in a target group is unhealthy, it routes to all of them anyway. So a broken health check on every instance may look like “health checks are red but the site works”. Don't treat that as fine. Any real failure will then also receive traffic.

The diagram starts at the blue box. Amber diamonds are the reason codes you read, and green boxes are the checks or fixes each one points to.

```mermaid
flowchart TD
  Start["describe-target-health<br/>read State and Reason"] --> Code{"Reason code?"}
  Code -->|"Target.ResponseCodeMismatch"| Path["Fix health path or matcher<br/>curl -i the path on the instance"]
  Code -->|"Target.Timeout"| SG["Allow ALB security group<br/>on target port; check port"]
  Code -->|"Target.FailedHealthChecks"| Listen["Is the app listening?<br/>ss -ltnp, service logs"]
  Code -->|"Target.NotInUse"| AZ["Enable the instance's AZ<br/>on the load balancer"]
  Code -->|"Elb.InitialHealthChecking"| Wait["Wait for healthy threshold"]
  classDef start fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef fix fill:#dcfce7,stroke:#15803d,color:#14532d
  class Start start
  class Code q
  class Path,SG,Listen,AZ,Wait fix
```

## Worked example

**Prerequisites:** AWS CLI v2 with `elasticloadbalancing:Describe*`, and Session Manager access to the instance. ARNs and IDs are placeholders, and the output is illustrative.

```bash
aws elbv2 describe-target-health --target-group-arn "$TG_ARN" \
  --query 'TargetHealthDescriptions[].[Target.Id,Target.Port,TargetHealth.State,TargetHealth.Reason,TargetHealth.Description]' \
  --output table
# | i-0abc123example | 8080 | unhealthy | Target.ResponseCodeMismatch | Health checks failed with these codes: [302] |

aws elbv2 describe-target-groups --target-group-arns "$TG_ARN" \
  --query 'TargetGroups[0].[HealthCheckPath,HealthCheckPort,Matcher.HttpCode]' --output text
# /   traffic-port   200
```

On the instance:

```bash
curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' http://localhost:8080/
# 302 http://localhost:8080/login        <- "/" redirects: the health check sees 302, not 200
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/healthz
# 200                                    <- the app has a proper health endpoint
```

Fix: point the check at the health endpoint, rather than accepting 302 as healthy.

```bash
aws elbv2 modify-target-group --target-group-arn "$TG_ARN" --health-check-path /healthz
```

**Verify:** after about `HealthyThresholdCount × interval`, `describe-target-health` shows `healthy`, and the ALB's `HealthyHostCount` metric rises. Requests in the instance's access log now come from the load balancer's private IPs.

**What can go wrong:** setting the matcher to `200-399` makes the check pass, but a login redirect doesn't prove the app can serve real requests. Prefer a real health endpoint.

## What changes if…

**Follow-up:** “Now the reason is `Target.Timeout`. `curl localhost:8080/healthz` on the instance returns 200 instantly. What's going on?”

<details>
<summary>Worked answer</summary>

The application is fine locally, so the request from the load balancer isn't reaching it. The most likely cause is the instance's security group not allowing inbound TCP 8080 from the ALB's security group. Check with `aws ec2 describe-security-groups` on the instance's group. Next, check a custom network ACL on the instance's subnet that blocks 8080 inbound, or the response to the ALB's ephemeral ports. The ALB uses ports 1024–65535 for its requests, per AWS's ephemeral-port guidance. Least likely is a host firewall dropping non-local traffic. Add the rule `TCP 8080 from sg-alb` and re-check.

**Common mistake:** “fixing” it by allowing 8080 from `0.0.0.0/0`. That exposes the app directly to the internet, bypassing the load balancer and any web application firewall rules on it. Reference the ALB's security group instead.

</details>

## Practice and references

**Exercise:** For each output, name the cause and the next command. (a) `unused / Target.NotInUse` (b) `unhealthy / Target.FailedHealthChecks` with the description “Health checks failed” and nothing in the app log (c) `unhealthy / Target.ResponseCodeMismatch` with codes `[404]`

<details>
<summary>Answer key</summary>

(a) The instance's Availability Zone isn't enabled on the load balancer, or the target group isn't attached to a listener rule. Check the ALB's subnets with `describe-load-balancers` and the rules with `describe-rules`.
(b) The connection probably failed, so the app isn't listening on the target port. Run `ss -ltnp` and check the service status. An empty app log suggests requests never reached the process.
(c) The health check path doesn't exist. Compare `HealthCheckPath` with the app's real route, for example `/health` versus `/healthz`.

</details>

**References**

- Official: [Health checks for Application Load Balancer target groups](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html) — Reading goal: learn the health states, every reason code, the defaults and the fail-open note.
- Official: [Troubleshoot your Application Load Balancers](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-troubleshooting.html) — Reading goal: read the “registered target is not in service” section and match each cause to a reason code.
- Study: [Custom network ACLs — ephemeral ports](https://docs.aws.amazon.com/vpc/latest/userguide/custom-network-acl.html) — Reading goal: note the port range Elastic Load Balancing uses for its requests.

**Related:** [F-005 web server times out](F-005-web-server-unreachable-on-ec2.md) · [S-001 detect and replace a hung process](../03-senior/S-001-hung-process-health-checks.md)
