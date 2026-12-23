# F-007 · Choose S3 storage classes for a year of logs

> “Our application writes about 2 TB of compressed logs to S3 every month. We query the last month a lot, auditors ask for older logs a few times a year, and we must keep a year. Everything sits in S3 Standard today. What would you change, and how much would it save?”

**ID:** F-007 · **Band:** Foundations · **Technology:** AWS · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Cost, Analytics, Architecture · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You match **storage classes to access patterns**: frequent, infrequent, archive. You automate the moves with an **S3 Lifecycle** rule that also **expires** data after the retention period.
- You know the catches that can erase savings: **minimum storage durations**, the **128 KB** minimum billable size for infrequent-access classes, **per-object transition charges**, **retrieval fees**, and archive classes that need a **restore** before you can read them.
- You show the arithmetic with stated assumptions, and say how the answer changes if usage changes.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd add a lifecycle rule to the log bucket:
- keep new logs in S3 Standard for 30 days, because that's when we query them a lot;
- move them to Standard-Infrequent Access until day 90;
- then move them to Glacier Flexible Retrieval;
- delete them at day 365, which meets the one-year requirement.

With illustrative prices, the steady-state bill drops from about USD 550 a month to about USD 165. The lifecycle transition requests add only a few dollars, because our files are large.

There are two conditions. First, the files have to be bigger than 128 KB. Tiny objects don't transition by default, and the per-object charges would cost more than they save, so I'd batch small logs first. Second, auditors must accept a few hours' wait, because Glacier Flexible objects need a restore before Athena or anything else can read them. If they need instant access, I'd use Glacier Instant Retrieval instead.

For the queries, I'd partition the logs by date in Athena, so a one-day query scans about 67 gigabytes instead of the whole month.”

</details>

## How it works and why

**Storage classes trade storage price against access cost and speed.** From AWS's storage-class table:

| Class | Typical use | Minimum storage duration | Minimum billable object size | Access |
| --- | --- | --- | --- | --- |
| S3 Standard | Frequent access | None | None | Milliseconds |
| S3 Standard-IA | Infrequent, but needs fast access | 30 days | 128 KB | Milliseconds, per-GB retrieval fee |
| S3 Glacier Instant Retrieval | Archive read about once a quarter | 90 days | 128 KB | Milliseconds, per-GB retrieval fee |
| S3 Glacier Flexible Retrieval | Archive read about once a year | 90 days | — | Restore first: minutes to hours |
| S3 Glacier Deep Archive | Rarely, if ever, read | 180 days | — | Restore first: hours |

**Minimum duration and size.** If you delete or move an object before its minimum duration, you are still charged for the full minimum. Objects smaller than 128 KB in IA classes are billed as 128 KB. S3 Lifecycle by default doesn't transition objects smaller than 128 KB at all, because every transition is a charged request. For tiny objects, the request charge can exceed any storage saving.

**Lifecycle rules** run asynchronously and are free to configure. You pay for the transition requests and then the new storage price. A rule can transition objects through classes and **expire** (delete) them. Expiration is what enforces “keep a year” and stops the bucket growing forever.

**Analytics side: partitions cut query cost.** Amazon Athena charges by data scanned. If logs are stored under keys like `logs/dt=2026-12-21/…` and the table is partitioned on `dt`, a query with `WHERE dt = '2026-12-21'` scans only that day's files. Athena can't read Glacier Flexible Retrieval or Deep Archive objects until they are restored. Glacier Instant Retrieval objects stay readable directly.

### Worked cost exercise

**Rates are illustrative round numbers for teaching, not quoted AWS prices.** Look up current prices for your Region on the S3 and Athena pricing pages before deciding. They change and they differ by Region.

| Item | Illustrative rate (USD) |
| --- | --- |
| Standard storage | 0.023 per GB-month |
| Standard-IA storage | 0.0125 per GB-month |
| Glacier Flexible Retrieval storage | 0.0036 per GB-month |
| Transition to Standard-IA | 0.01 per 1,000 requests |
| Transition to Glacier Flexible | 0.03 per 1,000 requests |
| Athena scanned data | 5 per TB |

**Assumptions:** 2,000 GB of new logs per month (decimal units), gzip files averaging 50 MB, so 40,000 objects per month. Retention is 365 days. Steady state means a full year of data is present.

**Steady-state storage:**

- All Standard: 12 months × 2,000 GB = 24,000 GB × 0.023 = **USD 552.00/month**.
- Tiered: months 0–1 in Standard (2,000 GB), months 1–3 in Standard-IA (4,000 GB), months 3–12 in Glacier Flexible (18,000 GB).
  - 2,000 × 0.023 = 46.00
  - 4,000 × 0.0125 = 50.00
  - 18,000 × 0.0036 = 64.80
  - Storage total = **USD 160.80/month**.
- Transitions: 40,000 objects each move twice. (40 × 0.01) + (40 × 0.03) = **USD 1.60/month**.
- Audit restores: 2 per year × 100 GB at a hypothetical 0.01/GB ≈ USD 2/year, which is negligible.
- **Saving ≈ 552.00 − 162.40 = USD 389.60/month (≈ 71%)**, or about USD 4,675/year.

**Athena query:** an unpartitioned query over the current month scans 2,000 GB ≈ 2 TB × 5 = USD 10 per query. A one-day partition scans ≈ 67 GB ≈ USD 0.33. At 20 queries a day, that is roughly USD 6,000 versus USD 200 a month.

**Sensitivity: what flips the decision.**

| Change | Effect | Decision |
| --- | --- | --- |
| Average file size 100 KB instead of 50 MB (20 million objects/month) | Objects below 128 KB don't transition by default. Forcing transitions costs 20,000 × (0.01 + 0.03) = USD 800/month, more than the saving | Batch small files into larger archives first, or keep them in Standard and expire them |
| Data 10× larger (20 TB/month) | Savings scale roughly linearly, to ~USD 3,900/month | Same policy, stronger case |
| Auditors need logs within seconds | Glacier Flexible needs a restore | Use Glacier Instant Retrieval for days 90–365. It costs more than Flexible but is still far below Standard |
| Logs re-read heavily after day 30 | IA retrieval fees grow per GB read | Move the IA transition later, or use S3 Intelligent-Tiering |

## Worked example

**Lifecycle configuration** (JSON for `aws s3api put-bucket-lifecycle-configuration`; the bucket name is a placeholder):

```json
{
  "Rules": [{
    "ID": "app-logs-tiering",
    "Status": "Enabled",
    "Filter": { "Prefix": "logs/" },
    "Transitions": [
      { "Days": 30, "StorageClass": "STANDARD_IA" },
      { "Days": 90, "StorageClass": "GLACIER" }
    ],
    "Expiration": { "Days": 365 },
    "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
  }]
}
```

```bash
aws s3api put-bucket-lifecycle-configuration --bucket acme-app-logs-example \
  --lifecycle-configuration file://lifecycle.json
aws s3api get-bucket-lifecycle-configuration --bucket acme-app-logs-example   # read it back
```

`GLACIER` is the API name for S3 Glacier Flexible Retrieval. If the bucket is **versioned**, add `NoncurrentVersionTransitions` and `NoncurrentVersionExpiration`. Otherwise old versions stay in Standard forever and quietly cost money.

**Verify over the following weeks:** S3 Storage Lens or the `BucketSizeBytes` CloudWatch metric (with the `StorageType` dimension) should show bytes moving from `StandardStorage` to `StandardIAStorage` and `GlacierStorage`. Check one old object with `aws s3api head-object` and look at its `StorageClass` field.

**What can go wrong:** the rule's prefix doesn't match the real key layout (`log/` versus `logs/`), so nothing moves. Always read back a sample object's storage class after the first transition date.

## What changes if…

**Follow-up:** “The security team adds a requirement: logs must not be deletable by anyone, even admins, for the full year. Does lifecycle still work?”

<details>
<summary>Worked answer</summary>

Use **S3 Object Lock** in compliance mode with a 365-day retention period. Compliance mode stops any user, including the root user, from deleting or overwriting a locked object version until retention ends. Lifecycle *transitions* still work, because they change the storage class, not the data. The *expiration* action can't remove locked versions before the retention date. Set expiration to 365 days or more, and expect expired objects to become delete markers on a versioned bucket, so add noncurrent-version expiration too. Object Lock requires versioning.

**Common mistake:** setting expiration to 30 days “to save money” while also promising one-year retention. Lifecycle deletes exactly as configured, and S3 has no recycle bin unless versioning is on. Write the retention requirement down first, then derive the rule from it.

</details>

## Practice and references

**Exercise:** Recompute the tiered monthly cost if you skip Standard-IA and transition straight from Standard to Glacier Instant Retrieval at day 30, using an illustrative rate of 0.004 per GB-month. Which design is cheaper, and what do you gain?

<details>
<summary>Answer key</summary>

Standard: 2,000 × 0.023 = 46.00. Glacier IR for months 1–12: 22,000 GB × 0.004 = 88.00. Total ≈ **USD 134/month** plus one transition per object. That is cheaper than the three-tier design (~USD 162) at these rates, *and* every log stays readable in milliseconds. The trade-off is higher per-GB retrieval fees and a 90-day minimum, which is fine here. The lesson is that a simpler policy can win, so calculate before adding tiers.

</details>

**References**

- Official: [Understanding and managing Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html) — Reading goal: note each class's minimum duration, minimum billable size and access model.
- Official: [Transitioning objects using S3 Lifecycle](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html) — Reading goal: find the 128 KB default behaviour and the charges for early transition.
- Official: [Partition your data (Amazon Athena)](https://docs.aws.amazon.com/athena/latest/ug/partitions.html) — Reading goal: see how a partition filter restricts the data scanned.
- Study: [Query restored Amazon Glacier objects (Athena)](https://docs.aws.amazon.com/athena/latest/ug/querying-glacier.html) — Reading goal: understand what auditors' queries require once logs are archived.

**Related:** [F-049 Loading files from Cloud Storage into a partitioned BigQuery table](F-049-google-cloud-gcs-to-bigquery-partitioned-load.md)
