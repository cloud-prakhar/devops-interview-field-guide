# S-031 · Design cleanup automation that can't wipe out production

> “Leadership wants an automated job that deletes unused cloud resources every night to cut costs. You're asked to design it. What stops it from deleting something important on the night its input data is wrong?”

**ID:** S-031 · **Band:** Senior · **Technology:** Python · **Style:** Architecture · **Roles:** Cloud Platform, SRE · **Domains:** Reliability, Cost, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **Two phases: mark, then sweep after a grace period.** Tag candidates with a delete-after date, tell owners, and delete only what is still a candidate when that date arrives.
- **Blast-radius guardrails that fail closed:** a maximum count and a maximum share of the inventory per run, and refuse to act on empty or partial data. Missing tags make everything look ownerless.
- **A pure planning step**, separate from the code that acts, with a dry run as the default and an explicit apply.
- **Least privilege enforced by AWS, not by the script:** the delete role can only act on resources that carry the mark tag.
- **Recovery and visibility:** a recovery path such as snapshots or Recycle Bin retention, an audit log, a kill switch and metrics. You can also explain how it fails safely.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd assume that one night the inventory will be wrong. Tags fail to load, an API returns a partial page, or someone changes the policy. The design should make that night boring.

First, split it into two phases. The nightly run doesn't delete what it finds. It tags each candidate with `cleanup:delete-after`, set seven days out, and notifies the owning team or a channel. On later nights it deletes only resources that are *already marked*, whose date has passed and that *still* match the policy. If someone adds an owner tag or reattaches a volume during the grace period, the next run removes the mark instead of deleting.

Second, guardrails that stop the run. Before acting, it compares the selection with the inventory size. If it wants more than, say, 50 resources or 5% of the fleet, it aborts and pages someone, and it refuses an empty inventory outright. That catches the classic failure: when a permission change stops tags being returned, every resource looks unowned.

Third, structure. A read-only discovery step, a pure `plan()` that produces mark, delete and unmark lists, then a thin executor. A dry run is the default, and the plan goes to a log or a pull request so it can be reviewed.

Fourth, enforcement outside the code. The executor's IAM role can only delete resources tagged with the mark key, using an `aws:ResourceTag` condition, so even a bug can't touch unmarked resources. Recovery comes from snapshots, or from a Recycle Bin retention rule for volumes. Every action goes to an audit log, there's a kill switch parameter the job checks first, and dashboards show marked, deleted and unmarked counts.”

</details>

## How it works and why

**Mark and sweep.** Marking is cheap and reversible: a tag. Deleting is not. The grace period turns "the automation decided" into "the automation proposed, and nobody objected for seven days". Re-checking the policy at sweep time matters as much as the grace period itself: a resource that was claimed or reattached must drop out.

**Guardrails that fail closed.**

| Guardrail | Catches |
| --- | --- |
| Max count per run (for example 50) | A policy change or bug that suddenly selects hundreds of resources |
| Max share of inventory (for example 5%) | Missing tags or wrong filters that make most resources look unowned |
| Refuse an empty or shrunken inventory | Failed or partial discovery calls, wrong account or wrong Region |
| Kill switch checked first | Lets on-call stop the job without a deploy |
| Dry run by default | A new policy runs for a week as a report before it acts |

**Enforcement by the platform.**
- **IAM.** AWS's EC2 example policies show conditions such as `"aws:ResourceTag/purpose": "test"` on destructive actions. Give the executor a role that allows `ec2:DeleteVolume` only where `aws:ResourceTag/cleanup:delete-after` exists. A separate tagging role adds and removes marks.
- **DryRun.** EC2 API actions such as `DeleteVolume` accept `DryRun`: the call checks permissions and returns `DryRunOperation` if allowed, or `UnauthorizedOperation` if not, without acting. Useful for proving the role is set up correctly.
- **Recovery.** The EBS User Guide describes Recycle Bin retention rules for EBS volumes, snapshots and EBS-backed AMIs. A deleted resource can be restored until its retention period ends. Volumes in the Recycle Bin are billed at the same rate as regular volumes, so a long retention reduces the savings. Alternatively, snapshot before deletion; the EBS User Guide suggests this, since deleted volume data is gone.

**Ownership.** Owner tags are the backbone. If a large share of resources has no owner, fix tagging first, for example with tag policies or required tags in your infrastructure-as-code modules. Otherwise the cleanup job is guessing.

The diagram shows a nightly run. Discovery feeds a pure planner; a guardrail check can stop everything. Marks and unmarks are reversible, and deletes go through a role that AWS restricts to marked resources.

```mermaid
flowchart LR
  K{"kill switch<br/>off?"} -->|"yes"| D["discover: read-only<br/>inventory + tags"]
  D -->|"inventory"| P["plan(): pure<br/>mark / delete / unmark"]
  P -->|"counts vs inventory"| G{"within 50 and 5%,<br/>inventory not empty?"}
  G -->|"no"| X["abort and page:<br/>nothing changed"]
  G -->|"yes, apply"| M["tag: delete-after = +7 days<br/>notify owners"]
  G -->|"yes, apply"| U["remove mark if claimed"]
  G -->|"yes, apply"| E["delete marked and expired<br/>role limited by aws:ResourceTag"]
  E -->|"retained"| R["Recycle Bin or snapshot"]
  E -->|"every action"| A["audit log + metrics"]
  classDef safe fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef check fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef danger fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef rec fill:#fef3c7,stroke:#d97706,color:#78350f
  class D,P,M,U safe
  class K,G check
  class E,X danger
  class R,A rec
```

## Worked example

**The planning core** (Python 3.12, tested with pytest 9.2.0). This is the decision logic only; the discovery and execution layers call AWS.

```python
MARK = "cleanup:delete-after"

def candidates(inventory, today, min_age_days=30):
    """Policy: unattached, old enough, no owner tag, not protected."""
    return [r for r in inventory
            if not r.attached
            and (today - r.created).days >= min_age_days
            and "owner" not in r.tags
            and r.tags.get("keep") != "true"]

def check_blast_radius(selected, inventory, max_count, max_fraction):
    if not inventory:
        raise GuardrailTripped("empty inventory: refusing to act on no data")
    frac = len(selected) / len(inventory)
    if len(selected) > max_count or frac > max_fraction:
        raise GuardrailTripped(f"{len(selected)} of {len(inventory)} selected ({frac:.0%}); "
                               f"limits are {max_count} and {max_fraction:.0%}")

def run(inventory, today, *, grace_days=7, max_count=50, max_fraction=0.05, apply=False):
    """Returns (to_mark, to_delete, to_unmark). Deletes only resources marked earlier that still qualify."""
    selected = candidates(inventory, today)
    check_blast_radius(selected, inventory, max_count, max_fraction)
    ids = {r.id for r in selected}
    to_mark = [r for r in selected if MARK not in r.tags]
    to_delete = [r for r in selected
                 if MARK in r.tags and dt.date.fromisoformat(r.tags[MARK]) <= today]
    to_unmark = [r for r in inventory if MARK in r.tags and r.id not in ids]   # claimed or reattached
    if apply:
        for r in to_mark:
            r.tags[MARK] = (today + dt.timedelta(days=grace_days)).isoformat()
        for r in to_unmark:
            del r.tags[MARK]
    return to_mark, to_delete, to_unmark
```

**Test results** (real run). The test fleet has 200 owned volumes, half of them attached, plus two orphans, one volume tagged `keep=true` and one created 3 days ago:

| Test | What it proves | Result |
| --- | --- | --- |
| First run | Marks `vol-orphan1` and `vol-orphan2`; deletes nothing | passed |
| Day +6, then day +7 | Nothing deleted before the date; both deleted on it | passed |
| Owner tag added during grace | `vol-orphan1` unmarked, only `vol-orphan2` deleted | passed |
| All tags missing | Guardrail trips | passed |
| Empty inventory | Guardrail trips | passed |

```text
$ pytest -q test_sweeper.py
.....                                                                    [100%]
5 passed in 0.01s
```

With every tag stripped, which is what a lost `ec2:DescribeTags` permission or a broken tag read looks like, the run stops before changing anything:

```text
GuardrailTripped: 103 of 204 selected (50%); limits are 50 and 5%
```

Without that check, the first run would have marked 103 volumes, and a week later deleted all 103, including 100 that belong to `team-a`.

**The executor's delete permission**, limited to marked resources (illustrative account ID):

```json
{
  "Effect": "Allow",
  "Action": "ec2:DeleteVolume",
  "Resource": "arn:aws:ec2:*:123456789012:volume/*",
  "Condition": { "Null": { "aws:ResourceTag/cleanup:delete-after": "false" } }
}
```

The `Null` condition set to `"false"` means "this tag key is present".

## What changes if…

**Follow-up:** “Six months in, teams complain that the 5% guardrail trips every time a big project is decommissioned, and someone has to run it by hand. Do you remove the guardrail?”

<details>
<summary>Answer</summary>

No. Make planned large cleanups a reviewed path instead of an exception to the safety net:
- **An approval override for one run:** a pull request or ticket that records the expected count, for example "project X, 340 volumes". The job may exceed the limit only for resources matching that approval, and only up to that number.
- **Scope the limit per owner or account**, not only globally. Decommissioning one project's account at 100% is normal; 40% of a shared production account is not.
- **Keep the marking phase and the grace period** even for approved runs, so mistakes in the approval are still catchable.
- **Track how often the guardrail trips, and why.** If it's often for legitimate reasons, adjust the thresholds with data, not by deleting the check.

**Common mistake:** adding a `--force` flag that skips every guardrail, and putting it in the scheduler "temporarily". The next bad inventory night then has no protection at all.

</details>

## Practice and references

**Exercise:** Your discovery step calls `DescribeVolumes` and `DescribeTags` separately and joins the results. One night `DescribeTags` is throttled, and the code catches the error and carries on with no tags. With the planner above and a fleet of 2,000 volumes, of which 30 are genuine orphans, what happens? Then name two changes that make discovery itself fail closed.

<details>
<summary>Answer key</summary>

Every volume without an attachment and older than 30 days looks unowned. With a fleet like the test one, about half are unattached, so roughly 1,000 would be selected, which is far over both 50 and 5% (100 of 2,000). The guardrail trips and nothing changes. The 30 real orphans wait a day, which is the right trade-off.

Two changes that make discovery fail closed:
- **Treat any failed or throttled discovery call as fatal.** Retry with backoff; if it still fails, abort the run. Never continue with partial data.
- **Check that the inventory is complete and consistent.** For example, compare the volume count with yesterday's within a tolerance. Or use a single call that returns tags with each resource: `DescribeVolumes` already includes `Tags` in each volume, so a separate join isn't needed.

This is a design exercise with no cloud cost.

</details>

**References**

- Official: [DeleteVolume API (DryRun)](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_DeleteVolume.html) — Reading goal: see how `DryRun` reports `DryRunOperation` or `UnauthorizedOperation`.
- Official: [Amazon EC2 example IAM policies](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ExamplePolicies_EC2.html) — Reading goal: study `aws:ResourceTag` conditions on destructive actions.
- Official: [Recycle Bin for EBS](https://docs.aws.amazon.com/ebs/latest/userguide/recycle-bin.html) — Reading goal: learn which resources it covers and how deleted resources are billed while retained.
- Official: [Delete an EBS volume](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-deleting-volume.html) — Reading goal: note the advice to snapshot first.
- Official: [IAM condition operators: Null](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_condition_operators.html) — Reading goal: understand how `Null` tests whether a key is present.
- Study: [Google SRE workbook: Configuration design and best practices](https://sre.google/workbook/configuration-design/) — Reading goal: think about designing configuration and automation inputs safely.

**Related:** [P-031 boto3 unattached EBS report](../02-practitioner/P-031-python-boto3-report-unattached-ebs-volumes.md) · [P-032 pytest and mocking](../02-practitioner/P-032-python-pytest-and-mocking-for-automation.md)
