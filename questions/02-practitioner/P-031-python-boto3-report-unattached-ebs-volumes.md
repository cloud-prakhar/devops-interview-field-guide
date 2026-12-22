# P-031 · Report unattached EBS volumes with boto3, safely

> “Finance wants a weekly list of unattached EBS volumes across our Regions, with size, age, owner and rough cost. Write the script. It must not change anything.”

**ID:** P-031 · **Band:** Practitioner · **Technology:** Python · **Style:** Hands-on · **Roles:** Cloud Platform, DevOps · **Domains:** Cost, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **Read-only by design:** the script calls only `DescribeVolumes`, and runs under a role that allows only `ec2:DescribeVolumes`. Then even a bug can't delete anything.
- **Filter on the server** with `status = available` (the API's name for "not attached"), rather than downloading everything.
- **Paginate.** A single call returns at most one page; a boto3 paginator follows `NextToken` until the end.
- **Loop over Regions explicitly**, because EBS volumes are regional.
- **Report, don't act.** Owner tags, age and a labelled cost estimate go in the report; deletion is a separate, reviewed step with a snapshot first. You can test it without an AWS account.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd make it impossible for the script to do damage, then make it correct.

Safety first: it calls only `describe_volumes`, and it runs under an IAM role whose policy allows only `ec2:DescribeVolumes`. If someone later adds a delete call by mistake, it fails with access denied.

For correctness, I'd use a boto3 paginator for `describe_volumes`, with a server-side filter `status = available`. That's the state the EC2 API uses for a volume that isn't attached to anything. A single call only returns one page; with lots of volumes, a script without a paginator silently reports part of the list. I'd loop over a given list of Regions, because volumes are regional, and set the client to standard retry mode so throttling doesn't break the run.

For each volume I'd output the Region, ID, type, size, age in days from `CreateTime`, the team tag and a cost estimate from a price table. I'd label that table as an estimate and keep it in one place, since prices vary by Region. I'd write CSV to stdout and a one-line summary to stderr, so finance can open the file.

The script doesn't delete anything. Deletion is a separate decision: confirm the owner, honour a `keep` tag, take a snapshot if the data might matter, then delete. That way a reporting bug can't become data loss.

To test it, I'd run it against LocalStack, and use botocore's `Stubber` for pagination, since it lets me serve exact multi-page responses.”

</details>

## How it works and why

**"Unattached" in API terms.** The `DescribeVolumes` filter `status` takes `creating | available | in-use | deleting | deleted | error`. The EBS User Guide says a new volume enters the `available` state once it is ready, and that you can attach an available volume to an instance in the same Availability Zone. So `available` means created and not attached.

**Pagination.** `DescribeVolumes` takes `MaxResults` and returns a `NextToken` when there are more items. A boto3 paginator handles the token loop. `PaginationConfig` controls `PageSize` (per call) and `MaxItems` (in total), and `StartingToken` resumes from a token. Paginators also support JMESPath filtering on the client side, but filtering on the server with `Filters` is cheaper.

**Least privilege.** The Service Authorization Reference lists `ec2:DescribeVolumes` as a List-level action. A role with only that action, plus the ability to be assumed by the scheduler, is enough for this report.

**Retries.** Boto3's retry guide describes `standard` mode, set through `botocore.config.Config(retries={"mode": "standard", "max_attempts": 5})`. Weekly reports across many Regions hit throttling more often than you'd expect.

**Deleting is a different job.** The EBS User Guide notes that after deletion the data is gone, so you can snapshot the volume first, and that you can't delete an attached volume. Keep that action in a separate, reviewed workflow.

The diagram shows the read-only path: one role, one paginated call per Region, and a report that people act on later.

```mermaid
flowchart LR
  S["weekly schedule"] -->|"assume role<br/>ec2:DescribeVolumes only"| P["script"]
  P -->|"paginate, Filter status=available"| R1["eu-west-1"]
  P -->|"paginate, Filter status=available"| R2["us-east-1"]
  R1 -->|"pages until no NextToken"| C["CSV report<br/>size, age, team, est. cost"]
  R2 -->|"pages until no NextToken"| C
  C -->|"humans review"| D["separate delete workflow:<br/>owner, keep tag, snapshot"]
  P -.->|"DeleteVolume attempt"| X["AccessDenied"]
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef human fill:#fef3c7,stroke:#d97706,color:#78350f
  class S,P,R1,R2 step
  class C ok
  class D human
  class X bad
```

## Worked example

**The script** (Python 3.12, boto3 1.42.91):

```python
#!/usr/bin/env python3
"""Report unattached ('available') EBS volumes. Read-only: calls only DescribeVolumes."""
import argparse
import csv
import datetime as dt
import sys

import boto3
from botocore.config import Config

# Hypothetical USD per GiB-month, for illustration. Use your Region's real prices.
PRICE_PER_GIB = {"gp3": 0.08, "gp2": 0.10, "io2": 0.125, "st1": 0.045, "sc1": 0.015}

def unattached_volumes(ec2):
    paginator = ec2.get_paginator("describe_volumes")
    pages = paginator.paginate(
        Filters=[{"Name": "status", "Values": ["available"]}],   # filtered server-side
        PaginationConfig={"PageSize": 500},
    )
    for page in pages:
        yield from page["Volumes"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", action="append", required=True)
    ap.add_argument("--endpoint-url")                           # for LocalStack tests
    args = ap.parse_args()

    cfg = Config(retries={"mode": "standard", "max_attempts": 5})
    now = dt.datetime.now(dt.timezone.utc)
    out = csv.writer(sys.stdout)
    out.writerow(["region", "volume_id", "type", "size_gib", "age_days", "team", "keep", "est_usd_month"])
    total_gib = total_usd = count = 0
    for region in args.region:
        ec2 = boto3.client("ec2", region_name=region, config=cfg, endpoint_url=args.endpoint_url)
        for v in unattached_volumes(ec2):
            tags = {t["Key"]: t["Value"] for t in v.get("Tags", [])}
            usd = v["Size"] * PRICE_PER_GIB.get(v["VolumeType"], 0)
            out.writerow([region, v["VolumeId"], v["VolumeType"], v["Size"],
                          (now - v["CreateTime"]).days, tags.get("team", "?"),
                          tags.get("keep", ""), f"{usd:.2f}"])
            total_gib += v["Size"]; total_usd += usd; count += 1
    print(f"{count} unattached volumes, {total_gib} GiB, about ${total_usd:,.2f}/month "
          f"at the hypothetical prices", file=sys.stderr)

if __name__ == "__main__":
    main()
```

**Real run against LocalStack 3.8** (local container, no AWS account, no charges). It was seeded with one instance and 23 volumes, 3 of them attached:

```text
$ python3 unattached_ebs.py --region eu-west-1 --endpoint-url http://localhost:4566 > report.csv
20 unattached volumes, 3290 GiB, about $180.70/month at the hypothetical prices
$ head -4 report.csv
region,volume_id,type,size_gib,age_days,team,keep,est_usd_month
eu-west-1,vol-df05e690,st1,500,0,data,,22.50
eu-west-1,vol-3edfd8c2,gp3,8,0,web,,0.64
eu-west-1,vol-83567829,gp2,50,0,ml,true,5.00
```

The 3 attached data volumes and the instance's root volume (24 volumes in total) are excluded by the server-side filter. The volume tagged `keep=true` is reported, but flagged.

**Pagination, tested with botocore's `Stubber`** (real run). LocalStack 3.8 returned all 20 volumes in one page and ignored `MaxResults`, so pagination needed stubbed responses: a first page of 500 volumes with `NextToken`, and a second page of 230 without one.

```text
paginator: 730 volumes
single call: 500 volumes, NextToken = page2
```

A script using one `describe_volumes()` call would have reported 500 of 730 volumes, with no error.

**The read-only policy** to attach to the scheduler's role:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": "ec2:DescribeVolumes", "Resource": "*" }
  ]
}
```

## What changes if…

**Follow-up:** “Finance now wants you to delete the volumes automatically if they've been unattached for 30 days. How do you change the design?”

<details>
<summary>Answer</summary>

Keep the report, and add a separate, cautious delete step:
- **Use a better signal than age.** `CreateTime` is when the volume was created, not when it was detached; a volume created a year ago may have been detached yesterday. Track first-seen-unattached dates between runs, or check CloudTrail `DetachVolume` events.
- **Exclusions:** skip anything tagged `keep`, anything without a known owner (ask instead), and anything created from a snapshot that is still needed.
- **Snapshot, then delete**, and keep the snapshot for a retention period. Snapshot storage is billed too, but it's cheaper than losing data.
- **Notify, then wait.** Post the list to owners, wait a grace period such as 7 days, then act on what's still unclaimed.
- **A separate role** with `ec2:CreateSnapshot` and `ec2:DeleteVolume`, limited by a tag condition, a dry run by default, and an explicit `--apply` flag.

**Common mistake:** adding `delete_volume` to the reporting script under the same role, using `CreateTime > 30 days` as "unused for 30 days". The first run deletes volumes that were detached minutes ago for maintenance.

</details>

## Practice and references

**Exercise:** Extend the script to group the report by team, printing GiB and estimated cost per team to stderr. On the LocalStack data above, which team has the most unattached GiB? Then explain why the `ml` team's figure includes a volume nobody should delete.

<details>
<summary>Answer key</summary>

Add a `collections.Counter` for GiB and one for dollars, keyed by `tags.get("team", "?")`, and print them sorted after the loop.

On the seeded data, `data` has the most: 1,308 GiB (about $71.64 a month at the hypothetical prices), then `web` with 1,266 GiB ($67.28) and `ml` with 716 GiB ($41.78). Together that's 3,290 GiB and $180.70, matching the summary line. The `ml` total includes the 50 GiB gp2 volume tagged `keep=true`, which the report shows but marks. Any delete workflow must exclude it, and the cost summary should show "kept" volumes separately, so they don't inflate the savings estimate.

It runs locally against LocalStack with no AWS charges. Afterwards, stop the container and remove the image.

</details>

**References**

- Official: [DescribeVolumes API](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_DescribeVolumes.html) — Reading goal: read the `status` filter values and `MaxResults` and `NextToken` pagination.
- Official: [Boto3 paginators](https://docs.aws.amazon.com/boto3/latest/guide/paginators.html) — Reading goal: use `get_paginator`, `PaginationConfig` and JMESPath filtering.
- Official: [Boto3 retries](https://docs.aws.amazon.com/boto3/latest/guide/retries.html) — Reading goal: configure standard retry mode.
- Official: [View information about an EBS volume](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-describing-volumes.html) — Reading goal: learn the volume states, including `available`.
- Official: [Delete an EBS volume](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-deleting-volume.html) — Reading goal: see why to snapshot first, and that attached volumes can't be deleted.
- Official: [Actions, resources and condition keys for Amazon EC2](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ec2.html) — Reading goal: confirm `ec2:DescribeVolumes` is a List-level action.
- Study: [botocore Stubber reference](https://docs.aws.amazon.com/botocore/latest/reference/stubber.html) — Reading goal: stub AWS responses to test pagination without an account.

**Related:** [P-030 retry with backoff and jitter](P-030-python-retry-with-exponential-backoff-and-jitter.md)
