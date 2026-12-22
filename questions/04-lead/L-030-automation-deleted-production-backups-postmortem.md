# L-030 · Our cleanup script deleted production backups: run the postmortem

> “Overnight, a Python snapshot-cleanup job deleted every EBS snapshot in the production account, including the database backups. Nobody touched the job. The engineer who wrote it is mortified. You lead the incident and the postmortem. What do you do in the first hour, and what does the postmortem produce?”

**ID:** L-030 · **Band:** Lead · **Technology:** Python · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Reliability, Security, Databases · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Stop it, then recover.** Disable the job and its credentials, check Recycle Bin retention and other copies, and restore protection, such as a fresh snapshot or backup of the production databases, before analysing anything.
- **Find the mechanism with evidence**: CloudTrail, job logs and the input file. Here, an empty list of IDs passed to `describe_snapshots` meant "all snapshots".
- **A blameless postmortem.** The question is why the system let one script, one bad input and one role destroy every backup, not who wrote the bug.
- **Layered, prioritised actions:**
  - code guards: refuse empty input, check that describe returns exactly the IDs asked for, cap the count;
  - platform controls: tag-conditioned IAM, Recycle Bin rules, backups in a locked vault in another account;
  - process: dry runs and canaries.
- **Communicate:** status updates during the incident, a clear statement of risk while backups were missing, and follow-up actions with owners and dates.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First hour: contain, protect, recover.

Contain: disable the scheduler entry and revoke or detach the job's IAM role, so nothing else runs while we investigate. Declare an incident and name roles: me as incident lead, someone on recovery, someone on comms.

Protect: right now production has no backups. So the most urgent action isn't analysis, it's taking fresh snapshots or on-demand backups of the critical databases and volumes, so we're covered against a second failure today.

Recover: check whether a Recycle Bin retention rule covered snapshots, because then they can be restored until the retention period ends. Check AWS Backup vaults, cross-account or cross-Region copies, and database-native backups. List what's unrecoverable, and tell the data owners what that means for restore points.

Then the mechanism. CloudTrail shows a `DescribeSnapshots` call with no snapshot IDs, followed by hundreds of `DeleteSnapshot` calls from the job's role. The job log shows the candidates file was empty, because the upstream report job had failed. The script passed that empty list straight to `describe_snapshots(SnapshotIds=[])`. boto3 drops an empty list from the request, so the API saw no ID filter and returned every snapshot the account owns. The script deleted them all.

The postmortem is blameless. The engineer made a reasonable-looking call; the system had no layer that would stop it. Actions in priority order:
- In the code: refuse empty input, require describe to return exactly the IDs asked for, and cap deletions per run.
- On the platform: the role may only delete snapshots carrying a cleanup tag, Recycle Bin rules on every account, and backups copied to a separate account in a locked vault.
- In process: every destructive job ships with a dry-run mode and a canary period.

Each action gets an owner and a date, and I'd review it at the next operations review.”

</details>

## How it works and why

**The mechanism, verified.** The `DescribeSnapshots` API documents `SnapshotId.N` as optional; when it's absent, the call describes every snapshot you have permission for, and `Owner.1=self` narrows that to your account's own. botocore serialises a Python empty list as no parameters at all. So `SnapshotIds=[]` is identical, on the wire, to not filtering by ID. `DescribeVolumes` behaves the same way: its docs say that if volume IDs aren't specified, all volumes are included. Any "describe the IDs I give you, then act on the result" pattern has this failure mode.

**Recovery options, fastest first.**

| Source | What it gives back | Condition |
| --- | --- | --- |
| Recycle Bin retention rule | The deleted snapshots themselves | Rule existed before deletion, still within retention |
| AWS Backup vault, ideally another account | Recovery points made by backup plans | Plans covered these resources |
| Cross-Region or cross-account snapshot copies | Older copies | Copy job existed |
| Database-native backups or replicas | Database data, not volume snapshots | Configured separately |

You can't delete a snapshot of an AMI's root device while that AMI is registered, so some snapshots may have survived the job. Check before assuming total loss.

**Why platform controls beat code fixes alone.**
- **IAM tag conditions** (`aws:ResourceTag/...` on `ec2:DeleteSnapshot`) stop the role deleting anything that wasn't explicitly marked, whatever the code does.
- **Recycle Bin** turns deletion into a recoverable state for the retention period.
- **AWS Backup Vault Lock**, in compliance mode after its grace time, enforces retention periods. That prevents early deletion of recovery points, even by privileged users, including the account root user.

**Blameless postmortems.** The Google SRE book describes a postmortem culture that focuses on the contributing causes of an incident without indicting any individual. If people are blamed, they hide information, and the next incident gets worse.

The diagram is the incident chain, with the layer that would have stopped each link.

```mermaid
flowchart LR
  U["upstream report job fails"] -->|"writes empty candidates file"| E["ids = []"]
  E -->|"describe_snapshots(SnapshotIds=[])"| A["API sees no ID filter:<br/>returns every snapshot"]
  A -->|"for s in snaps: delete"| D["all snapshots deleted,<br/>incl. prod DB backups"]
  G1["guard: refuse empty input<br/>and check returned IDs"] -.->|"would stop"| E
  G2["IAM: delete only if tagged<br/>for cleanup"] -.->|"would stop"| D
  G3["Recycle Bin + locked vault<br/>in another account"] -.->|"would recover"| D
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef guard fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class U,E warn
  class A,D bad
  class G1,G2,G3 guard
```

## Worked example

**Proving the mechanism offline** (real run, boto3 1.42.91). A `before-send` hook captures the request body and stops it before it reaches AWS:

```python
ec2.meta.events.register("before-send.ec2.*", capture)
ec2.describe_snapshots(OwnerIds=["self"], SnapshotIds=ids)
```

```text
SnapshotIds=['snap-0abc123example']    -> request body: Action=DescribeSnapshots&Version=2016-11-15&Owner.1=self&SnapshotId.1=snap-0abc123example
SnapshotIds=[]                         -> request body: Action=DescribeSnapshots&Version=2016-11-15&Owner.1=self
```

The second request asks for all of the account's own snapshots.

**Replaying the night with botocore's `Stubber`** (real run, six stubbed snapshots: two dev, three prod, one staging):

```python
def buggy(ec2, ids):
    snaps = ec2.describe_snapshots(OwnerIds=["self"], SnapshotIds=ids)["Snapshots"]
    for s in snaps:
        ec2.delete_snapshot(SnapshotId=s["SnapshotId"])
    return [s["SnapshotId"] for s in snaps]

def fixed(ec2, ids, max_delete=20):
    if not ids:
        raise Refused("no candidate IDs: refusing to call describe with an empty filter")
    if len(ids) > max_delete:
        raise Refused(f"{len(ids)} candidates exceeds max_delete={max_delete}")
    snaps = ec2.describe_snapshots(OwnerIds=["self"], SnapshotIds=ids)["Snapshots"]
    found = {s["SnapshotId"] for s in snaps}
    if found != set(ids):                                   # the API must return exactly what we asked for
        raise Refused(f"describe returned {len(found)} snapshots for {len(ids)} IDs")
    for s in snaps:
        if s.get("Tags") and {"Key": "env", "Value": "prod"} in s["Tags"]:
            raise Refused(f"{s['SnapshotId']} is tagged env=prod")
        ec2.delete_snapshot(SnapshotId=s["SnapshotId"])
    return sorted(found)
```

```text
buggy, empty input -> ['snap-0a1example', 'snap-0a2example', 'snap-0b1example', 'snap-0b2example', 'snap-0b3example', 'snap-0c1example']
fixed, empty input -> Refused: no candidate IDs: refusing to call describe with an empty filter
fixed, normal night -> ['snap-0a1example', 'snap-0a2example']
```

**An illustrative postmortem summary** (fictional times and counts):

| Time | Event |
| --- | --- |
| 01:00 | Upstream report job fails on an expired token; writes an empty candidates file |
| 02:00 | Cleanup job runs; 1 `DescribeSnapshots` with no IDs; 412 `DeleteSnapshot` calls succeed, 3 fail (AMI root snapshots) |
| 06:40 | DBA notices the backup dashboard shows no restore points |
| 06:55 | Incident declared; job disabled and role detached |
| 07:20 | Fresh on-demand snapshots of the 9 production databases started |
| 08:10 | Recycle Bin rule found for the production account only (7-day retention); restores begin |

| Action | Type | Owner | Priority |
| --- | --- | --- | --- |
| Guard against empty input; check returned IDs; cap per run | Code | Job owner | This week |
| Restrict `ec2:DeleteSnapshot` to resources tagged for cleanup | Platform | Cloud platform | This week |
| Recycle Bin rules for snapshots in every account | Platform | Cloud platform | Two weeks |
| Copy backups to a separate account with a locked vault | Platform | Backup owners | This quarter |
| Upstream job failure stops downstream jobs; alert on empty outputs | Process | Job owner | Two weeks |
| Review all destructive automation for the same pattern | Programme | SRE lead | This quarter |

## What changes if…

**Follow-up:** “An executive asks why the engineer who wrote the script isn't being disciplined. How do you respond?”

<details>
<summary>Answer</summary>

Explain what blame would cost, and what we're doing instead:
- **The bug was a reasonable mistake.** An empty list meaning "everything" is surprising API behaviour. Any of us could have written it, and code review didn't catch it either.
- **The real failure was that one mistake could destroy every backup.** There was no tag restriction on deletes, no protected copy in another account, and no check on the job's input. Those are system and leadership decisions, and they're what the actions fix.
- **Blame makes the next incident worse.** People hide mistakes and delay reporting. Here, a fast, honest timeline from the engineer is what let us restore from the Recycle Bin within its retention window.

Then offer what the executive actually needs: the risk window (how long production had no backups), what was lost for good, and the dated actions that make a repeat impossible rather than merely less likely.

**Common mistake:** ending the postmortem with "engineer to be more careful" and "add a code review step". Neither survives the next tired engineer or rushed review. Controls that hold regardless of the code (IAM conditions, retention, locked copies) are what change the outcome.

</details>

## Practice and references

**Exercise:** Search a codebase you know (or write a small example) for calls like `describe_*(…Ids=some_list)` and `list` filters fed from variables. For each, ask: what happens if the list is empty? Then write a helper that every destructive script must use to call such APIs safely. What does it check?

<details>
<summary>Answer key</summary>

A safe helper, for example `describe_exact(client, method, id_param, ids)`, should:
1. **Refuse an empty `ids` list**, raising an error instead of making the call.
2. **Make the call, then check the returned IDs equal the requested set.** Missing IDs, or extra ones, mean the filter didn't work as intended.
3. **Enforce a maximum count**, set per job, with an explicit, reviewed override.
4. **Log the request and response IDs**, so the audit trail shows exactly what was targeted.

For EC2 `DescribeSnapshots` and `DescribeVolumes`, step 1 matters because an empty list is sent as no parameter at all, which the API documents as "all" (verified above by capturing the request body). Test the helper with botocore's `Stubber`, as in the replay. It runs offline with no cost.

</details>

**References**

- Official: [DescribeSnapshots API](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_DescribeSnapshots.html) — Reading goal: read what happens when `SnapshotId.N` is omitted.
- Official: [DeleteSnapshot API](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_DeleteSnapshot.html) — Reading goal: note the AMI root snapshot restriction.
- Official: [Recycle Bin](https://docs.aws.amazon.com/ebs/latest/userguide/recycle-bin.html) — Reading goal: learn how retention rules make deleted snapshots recoverable.
- Official: [AWS Backup Vault Lock](https://docs.aws.amazon.com/aws-backup/latest/devguide/vault-lock.html) — Reading goal: understand compliance mode and protection from early deletion.
- Official: [Google SRE book: Postmortem culture](https://sre.google/sre-book/postmortem-culture/) — Reading goal: run a blameless postmortem that focuses on contributing causes.
- Study: [botocore Stubber reference](https://docs.aws.amazon.com/botocore/latest/reference/stubber.html) — Reading goal: replay an incident offline with stubbed responses.

**Related:** [S-031 safe cleanup automation design](../03-senior/S-031-python-safe-cleanup-automation-design.md) · [P-031 boto3 unattached EBS report](../02-practitioner/P-031-python-boto3-report-unattached-ebs-volumes.md)
