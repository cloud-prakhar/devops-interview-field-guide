# F-009 · EBS, instance store, EFS or S3?

> “I need storage for four things: a PostgreSQL data directory on one EC2 instance, a scratch area for video transcoding, user uploads shared by four web servers, and nightly backups. What would you pick for each, and why?”

**ID:** F-009 · **Band:** Foundations · **Technology:** AWS · **Style:** Concept · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Databases, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You distinguish **block storage attached to one instance** (EBS, instance store), a **shared file system** (EFS) and **object storage** (S3), and you match each to how the data is accessed.
- You know the **lifetime rules**. Instance-store data is lost when the instance stops, hibernates or terminates. EBS volumes live independently of the instance, but by default in a single Availability Zone.
- You think about **failure and recovery** for each choice: snapshots, replication and what happens if a zone fails.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“For the PostgreSQL data directory I'd use an EBS volume, which is network block storage that survives a reboot or stop. gp3 is a sensible default. An EBS volume lives in one Availability Zone, so I'd protect it with regular snapshots, or better, use Amazon RDS if I don't need to manage PostgreSQL myself.

For transcoding scratch space I'd use the instance store if the instance type has one. It's physically attached and very fast, and losing it is fine because the job can restart. Its data is erased when the instance stops or terminates.

For uploads shared by four web servers I'd use either Amazon EFS, a managed NFS file system they can all mount, or better, S3, with the app writing objects through the SDK. S3 scales without capacity planning and serves files directly through CloudFront.

For nightly backups I'd use S3 with versioning and a lifecycle rule, ideally in another account or Region so one mistake can't delete both the data and the backups.”

</details>

## How it works and why

| | Amazon EBS | Instance store | Amazon EFS | Amazon S3 |
| --- | --- | --- | --- | --- |
| Type | Network block device | Physically attached block device | Shared file system (NFSv4) | Object storage over HTTPS API |
| Attach to | One instance (Multi-Attach for some types) | Its own host only | Many instances, across AZs | Anything with network access and IAM permissions |
| Scope | One Availability Zone by default; AWS now also offers multi-AZ volumes | One host | Regional (multi-AZ) or One Zone | Regional |
| Survives stop? | Yes | **No**: blocks are cryptographically erased on stop, hibernate or terminate | Yes | Yes |
| Typical use | Databases, boot volumes | Caches, scratch, temporary buffers | Shared content, home directories, legacy apps that need a file path | Uploads, backups, logs, data lakes, static websites |
| Backup | Incremental snapshots stored by AWS | None; rebuild or copy elsewhere | AWS Backup | Versioning, replication, Object Lock |

**Why EBS for a self-managed database.** PostgreSQL wants a block device with a real file system and low-latency `fsync`. An EBS volume outlives the instance. If the instance fails you can attach the volume to a replacement in the **same AZ**. gp3 volumes include a baseline of 3,000 IOPS (input/output operations per second), and you can buy more independently of size. EBS snapshots are **incremental**: only changed blocks are saved, so frequent snapshots are cheap. Snapshots are crash-consistent unless you coordinate with the database. For anything important, use PostgreSQL's own backups or RDS automated backups as well.

**Why instance store for scratch.** It is the fastest option and included in the instance price, but data persists only through a reboot. Design jobs to be restartable, and write final outputs to S3.

**Shared uploads: EFS versus S3.** EFS gives every server the same POSIX file path, which suits software that expects a directory. S3 removes the file-system layer entirely. Uploads go to S3, and readers fetch by key or URL. It scales without limits you manage, integrates with lifecycle and CloudFront, and avoids a mount point. When you control the code, S3 is usually the better choice.

**Backups belong somewhere separate.** A backup in the same account and Region, deletable by the same role, protects against disk failure but not against an operator mistake or a compromised credential. Use versioning plus cross-account or cross-Region copies.

Read the diagram as a decision path from the top. The amber diamonds are the questions you ask about the data, and the green boxes are the storage choices.

```mermaid
flowchart TD
  Q1{"Can the data be lost<br/>when the instance stops?"} -->|"Yes: scratch or cache"| IS["Instance store"]
  Q1 -->|No| Q2{"Do several instances<br/>need it at once?"}
  Q2 -->|"No: one server, block device"| EBS["EBS volume<br/>plus snapshots"]
  Q2 -->|Yes| Q3{"Does the software need<br/>a file path?"}
  Q3 -->|Yes| EFS["EFS file system"]
  Q3 -->|"No: app can use an API"| S3["S3 bucket"]
  EBS -.->|"Incremental snapshots"| S3B["Backups: S3 and AWS Backup<br/>separate account or Region"]
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef store fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef backup fill:#dbeafe,stroke:#2563eb,color:#172554
  class Q1,Q2,Q3 q
  class IS,EBS,EFS,S3 store
  class S3B backup
```

## Worked example

**Inspect what an instance actually has (read-only).** Run on the instance, with the AWS CLI for the second part. Output is illustrative.

```bash
lsblk -o NAME,SIZE,TYPE,MOUNTPOINT,MODEL
# nvme0n1      20G disk                 Amazon Elastic Block Store     <- EBS root volume
# nvme1n1     100G disk /var/lib/pgsql  Amazon Elastic Block Store     <- EBS data volume
# nvme2n1     237G disk /scratch        Amazon EC2 NVMe Instance Storage   <- instance store: ephemeral!

aws ec2 describe-volumes --filters Name=attachment.instance-id,Values=i-0abc123example \
  --query 'Volumes[].[VolumeId,VolumeType,Size,Iops,AvailabilityZone]' --output table
```

**Take and verify a snapshot of the data volume:**

```bash
aws ec2 create-snapshot --volume-id vol-0data123example --description "pg data $(date -u +%F)" \
  --tag-specifications 'ResourceType=snapshot,Tags=[{Key=app,Value=orders}]'
aws ec2 describe-snapshots --owner-ids self --filters Name=volume-id,Values=vol-0data123example \
  --query 'Snapshots[].[SnapshotId,State,StartTime]' --output table   # wait for "completed"
```

**Prove the backup works:** create a volume from the snapshot in a test AZ, attach it to a scratch instance, mount it read-only and start PostgreSQL against a copy. A snapshot you have never restored is a hope, not a backup. Volumes and snapshots incur storage charges, so delete the test volume afterwards.

**What can go wrong:** writing the database to `/scratch` because “it's faster”. The first stop/start for maintenance erases it. `lsblk`'s `MODEL` column tells you which disks are instance store.

## What changes if…

**Follow-up:** “The Availability Zone holding the PostgreSQL instance and its EBS volume goes down. What are your options?”

<details>
<summary>Worked answer</summary>

The volume can't be attached to an instance in another AZ. With snapshots, you create a new volume from the latest snapshot **in a healthy AZ**, launch an instance there and start PostgreSQL. Data written after the last snapshot is lost, so your recovery point is the snapshot interval. To do better, run a replica in a second AZ: a PostgreSQL streaming replica, or RDS Multi-AZ, which keeps a synchronous standby and fails over automatically. AWS's newer multi-AZ EBS volumes, which replicate synchronously across two AZs, are another option to evaluate for self-managed setups.

**Common mistake:** assuming an EBS volume is “in the cloud, so it's replicated everywhere”. Its default replication is *within* its Availability Zone. It protects against a disk failure, not a zone failure. Plan cross-AZ protection explicitly.

</details>

## Practice and references

**Exercise:** A team stores user session files on the instance store of three web servers behind a load balancer. Users get logged out randomly, and everyone loses their session after a deployment. Explain both symptoms and propose a fix.

<details>
<summary>Answer key</summary>

Random logouts happen because each server has its own local files, and the load balancer sends a user's next request to a different server that has no session file. Mass logout after a deployment happens because instances were replaced or stopped, which erases the instance store. Fix: store sessions in a shared, durable service, such as ElastiCache, DynamoDB or the database, not on local disk. EFS would fix the sharing but is a slow and fragile session store.

</details>

**References**

- Official: [Data persistence for instance store volumes](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-store-lifetime.html) — Reading goal: memorise which lifecycle events keep or erase instance-store data.
- Official: [Amazon EBS volumes](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-volumes.html) — Reading goal: confirm the single-AZ default and read about multi-AZ volumes.
- Official: [What is Amazon EFS?](https://docs.aws.amazon.com/efs/latest/ug/whatisefs.html) — Reading goal: compare Regional and One Zone file systems.
- Study: [Amazon EBS snapshots](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-snapshots.html) — Reading goal: understand incremental snapshots and why deleting one may not reduce cost.

**Related:** [F-007 S3 storage classes for logs](F-007-s3-lifecycle-for-log-archives.md)
