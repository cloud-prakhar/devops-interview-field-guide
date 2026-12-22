# P-008 · Design and review an SQS + Lambda order pipeline

> “Checkout puts each order on an SQS queue, and a Lambda function charges the card and writes the order to DynamoDB. Sometimes customers get charged twice, and failed orders vanish. Redesign it, and review it against the AWS Well-Architected Framework.”

**ID:** P-008 · **Band:** Practitioner · **Technology:** AWS · **Style:** Architecture · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Architecture, Reliability, Well-Architected, Databases · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You explain the double charge from **at-least-once delivery** (standard queues can deliver a message more than once) plus a missing **idempotency key**. You explain “vanishing” orders from a missing **dead-letter queue** or from errors swallowed in code.
- You configure the event source correctly: **visibility timeout ≥ 6× the function timeout**, **partial batch responses**, a **DLQ with maxReceiveCount**, and **maximum concurrency** to protect downstream systems.
- You apply the Well-Architected pillars to *this* workload with **risk, evidence, improvement and downside**, rather than listing pillar names.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Two separate bugs.

Double charges happen because an SQS standard queue is at-least-once. The same message can arrive twice, and a batch is retried if any record fails or the function times out. So the handler must be idempotent. Checkout creates an `order_id` before enqueueing. The function records ‘charge in progress’ for that ID with a DynamoDB conditional write, and passes the same ID to the payment provider as its idempotency key. A redelivery then can't charge again.

Vanishing orders mean failures aren't captured. I'd add a dead-letter queue with `maxReceiveCount` around 5, turn on partial batch responses so one bad order doesn't retry its whole batch, and alarm on DLQ depth and on the age of the oldest message.

I'd set the queue's visibility timeout to at least six times the function timeout, as AWS recommends, so messages don't reappear while still being processed. I'd also cap maximum concurrency so a backlog doesn't overwhelm the payment provider.

For the Well-Architected review: reliability was the high risk, with no DLQ and no idempotency; the fixes above address it. Security: encrypt the queue, and give the function only `sqs:ReceiveMessage`/`DeleteMessage` on its queue and access to its own table. Cost and performance are fine at this volume, with one downside: the idempotency table adds a small write per order.”

</details>

## How it works and why

**Workload and assumptions.** ~20 orders/s at peak, up to 200/s on sale days. Payment provider allows 100 concurrent requests. Each order must be charged at most once and must never be silently lost. Processing takes ~800 ms, mostly the payment call.

**Why duplicates happen.** AWS documents that SQS **standard queues** guarantee at-least-once delivery: more than one copy may be delivered, and messages may arrive out of order. With Lambda, a whole batch is also retried if the function throws or times out, unless partial batch responses are enabled. So duplicates are normal. Correctness has to come from the consumer.

**Idempotency, end to end.**
1. Checkout creates `order_id` (a UUID) *before* enqueueing and stores the order as `PENDING`.
2. The function does a conditional write, `attribute_not_exists(order_id) OR status = PENDING`, to claim the order as `CHARGING`.
3. It calls the payment provider with `Idempotency-Key: order_id`, if the provider supports it, so even a crash after the provider charged but before you recorded it is safe on retry.
4. It writes `PAID` with a conditional update. A duplicate message sees `PAID` and returns success without doing anything.

Powertools for AWS Lambda has an idempotency utility that implements the “claim, run, store the result” pattern with a DynamoDB table.

**Event source settings that matter:**

| Setting | Value | Why |
| --- | --- | --- |
| Visibility timeout | ≥ 6 × function timeout (Lambda docs) | The message stays hidden through throttling and retries, avoiding parallel duplicate processing |
| Function timeout | 30 s (payment client timeout 10 s) | Fail fast; the timeout must be ≤ the visibility timeout (Lambda validates this) |
| Batch size | 10 | Throughput versus blast radius of a failure |
| `ReportBatchItemFailures` | On | Only failed records return to the queue, not the whole batch |
| DLQ + `maxReceiveCount` | 5 | Poison messages stop retrying and are kept for inspection |
| Maximum concurrency | e.g. 80 | Keeps payment calls under the provider's limit of 100 |

**Why FIFO isn't the default answer.** FIFO queues deduplicate *sends* within a 5-minute window and preserve order per message group. That helps if the producer retries, but the consumer still needs idempotency, and FIFO has lower throughput limits. Use it when ordering per customer truly matters.

### Well-Architected review (AWS, six pillars)

| Pillar | Risk | Evidence | Improvement | Downside |
| --- | --- | --- | --- | --- |
| Reliability (high risk) | Double charges, lost orders | Payment provider shows duplicate charges with the same `order_id` within seconds; no `RedrivePolicy` on the queue | Idempotency key + conditional writes; DLQ with `maxReceiveCount` 5; partial batch responses | Extra DynamoDB writes; redrive process needs an owner |
| Operational excellence | Failures found by customers, not alarms | No alarms on DLQ depth or `ApproximateAgeOfOldestMessage` | Alarms + runbook for inspecting and redriving the DLQ | On-call load until noisy cases are fixed |
| Security | Over-broad function role; unencrypted queue | Role has `sqs:*` and `dynamodb:*` on `*` | Least-privilege role; SSE on the queue; payment secret in Secrets Manager | Policy maintenance effort |
| Performance efficiency | Backlog storms overload the provider | 429s from the provider during a sale | Maximum concurrency 80; payment client timeouts; backoff | Longer queue time during peaks |
| Cost optimization | Wasted invocations on retries of whole batches | Duplicate `Invocations` per message ID | Partial batch responses; right-size memory using measured duration | Small code change and tests |
| Sustainability | Idle polling or wasted retries | Low traffic overnight | Default scaling already reduces pollers; fewer retries means less waste | None significant |

AWS also publishes a **Serverless Applications Lens** with workload-specific questions for this kind of design.

Read the diagram left to right. The green path is a successful order. The amber DLQ path catches repeated failures. The blue DynamoDB table is what makes a redelivered message harmless.

```mermaid
flowchart LR
  Checkout["Checkout service<br/>creates order_id"] -->|"SendMessage"| Q["SQS standard queue<br/>visibility 180 s, SSE"]
  Q -->|"Batches of 10, max concurrency 80"| Fn["Lambda order processor<br/>timeout 30 s"]
  Fn -->|"Conditional write: claim order_id"| DB[("DynamoDB orders<br/>status per order_id")]
  Fn -->|"Charge with Idempotency-Key = order_id"| Pay["Payment provider"]
  Fn -->|"Partial batch response: failed IDs only"| Q
  Q -->|"After 5 receives"| DLQ["Dead-letter queue<br/>alarm on depth"]
  DLQ -.->|"Inspect, fix, redrive"| Q
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class Checkout,DB src
  class Q,Fn,Pay ok
  class DLQ warn
```

## Worked example

**Handler sketch (Python 3.12, boto3).** It shows the claim with a conditional write, the payment call with an idempotency key, and partial batch responses. `charge_card` is your payment client.

```python
import json, os, boto3
from botocore.exceptions import ClientError

table = boto3.resource("dynamodb").Table(os.environ["ORDERS_TABLE"])

def process(order: dict) -> None:
    oid = order["order_id"]
    try:   # claim: only one invocation may move PENDING -> CHARGING
        table.update_item(
            Key={"order_id": oid},
            UpdateExpression="SET #s = :charging",
            ConditionExpression="#s = :pending",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":charging": "CHARGING", ":pending": "PENDING"},
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        item = table.get_item(Key={"order_id": oid}).get("Item", {})
        if item.get("status") == "PAID":
            return                      # duplicate delivery: already done, succeed quietly
        if item.get("status") != "CHARGING":
            raise ValueError(f"order {oid} in unexpected state {item.get('status')!r}")  # -> retry, then DLQ
        # CHARGING: a previous attempt may have crashed mid-charge; the provider's
        # idempotency key makes a repeat call safe, so continue
    charge_card(amount=order["amount"], currency=order["currency"], idempotency_key=oid)
    table.update_item(Key={"order_id": oid}, UpdateExpression="SET #s = :paid",
                      ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":paid": "PAID"})

def handler(event, context):
    failures = []
    for record in event["Records"]:
        try:
            process(json.loads(record["body"]))
        except Exception:               # report only this message as failed; it will be retried
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
```

**Test the idempotency locally** with a fake table and payment client: deliver the same message twice and assert `charge_card` was called once and the final status is `PAID`.

**Queue configuration (AWS CLI v2; names are placeholders):**

```bash
aws sqs set-queue-attributes --queue-url "$QUEUE_URL" --attributes '{
  "VisibilityTimeout": "180",
  "RedrivePolicy": "{\"deadLetterTargetArn\":\"arn:aws:sqs:eu-west-1:123456789012:orders-dlq\",\"maxReceiveCount\":\"5\"}",
  "SqsManagedSseEnabled": "true" }'
aws lambda update-event-source-mapping --uuid "$ESM_UUID" --batch-size 10 \
  --function-response-types ReportBatchItemFailures --scaling-config MaximumConcurrency=80
```

**Verify:** send a poison message (invalid JSON). It should reach the DLQ after 5 receives while other messages in its batches succeed. The DLQ alarm should fire. `ApproximateAgeOfOldestMessage` should stay low during a load test at 200 orders/s.

## What changes if…

**Follow-up:** “The payment provider has no idempotency key support. What then?”

<details>
<summary>Worked answer</summary>

You can't make the external call itself idempotent, so you narrow the window and add reconciliation. Claim the order (`CHARGING`) before calling, and use a provider-side reference you control, such as the `order_id` in the charge's metadata or description. On a retry that finds `CHARGING`, **query the provider** for a charge with that reference before charging again. Run a scheduled reconciliation that matches provider charges to orders and refunds duplicates automatically, with alerting. Document the residual risk: a crash between the provider's charge and your query result can still double-charge, very rarely, and reconciliation catches it.

**Common mistake:** relying on FIFO queue deduplication to prevent double charges. It only stops duplicate *sends* within 5 minutes. A Lambda timeout after the charge still causes redelivery, and the charge happens again. Idempotency must live in the consumer and the payment call.

</details>

## Practice and references

**Exercise:** The function timeout is 60 s and the queue's visibility timeout is 30 s. Predict what happens under load, and what Lambda does when you try to create this event source mapping.

<details>
<summary>Answer key</summary>

Lambda validates that the function timeout isn't greater than the queue's visibility timeout. It returns an error when you create or update the mapping, so you can't build this. Had it been allowed, messages would become visible again after 30 s while the first invocation was still working, so a second invocation would process the same order in parallel. That is the double-charge scenario. Set the visibility timeout to at least 6 × 60 = 360 s.

</details>

**References**

- Official: [Amazon SQS standard queues](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/standard-queues.html) — Reading goal: confirm at-least-once delivery and possible out-of-order messages.
- Official: [Configuring an SQS event source mapping](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html) — Reading goal: find the six-times visibility timeout guidance and the timeout validation.
- Official: [Handling errors for an SQS event source in Lambda](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html) — Reading goal: learn partial batch responses with `ReportBatchItemFailures`.
- Official: [Configuring scaling behavior for SQS event source mappings](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-scaling.html) — Reading goal: understand maximum concurrency and how pollers scale.
- Study: [Powertools for AWS Lambda (Python) — Idempotency](https://docs.aws.amazon.com/powertools/python/latest/utilities/idempotency/) — Reading goal: compare the utility's design with the hand-written claim pattern above.
- Study: [AWS Well-Architected Serverless Applications Lens](https://docs.aws.amazon.com/wellarchitected/latest/serverless-applications-lens/welcome.html) — Reading goal: skim the reliability questions and map them to this pipeline.

**Related:** [P-001 three-tier request path](P-001-three-tier-orders-on-aws.md) · [P-007 streaming events to Athena](P-007-streaming-events-to-athena.md)
