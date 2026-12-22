# P-029 · Every Terraform run fails on a state lock nobody holds

> “Since a CI runner was killed during a deploy an hour ago, every plan for the payments stack fails with ‘Error acquiring the state lock’. The team wants to run `force-unlock` right now. What do you check first, and what else could the killed run have left behind?”

**ID:** P-029 · **Band:** Practitioner · **Technology:** Terraform · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You read the **Lock Info** (ID, Who, Operation, Created) and **prove the holder is dead** before unlocking. That means checking the runner, the job and the process.
- You know where the lock lives: for S3 with `use_lockfile`, a `<key>.tflock` object next to the state. It persists after a hard kill, because nothing was left to delete it.
- **`force-unlock` with the exact lock ID**, and only once you're sure. The ID check stops you removing a different, newer lock.
- **The real risk is after unlocking.** The killed apply may have created real resources without recording them in state. You plan, look for duplicates, and import what was orphaned.
- **Prevention:**
  - don't cancel apply jobs mid-run (queue them instead);
  - give jobs graceful termination time;
  - alert on locks older than the longest normal apply.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd read the error's Lock Info: ID, who holds it, the operation, and when it was created. If it says an apply from the CI runner an hour ago, I check that runner and job. Is the job finished or cancelled? Is the machine gone, or is a `terraform` process still running? If anything is still running, I wait. Unlocking under a live apply means two writers.

Once I'm sure the holder is dead, I run `terraform force-unlock` with that exact ID. If I pass a different ID, Terraform refuses, which protects against unlocking a lock someone else took a minute ago.

Then the important part: the killed apply may have half-finished. Terraform writes state as resources complete, but a `kill -9` can stop it before it records something it already created. So I run a plan and read it carefully:
- Creates for things that already exist point to orphans. I'd find them in the cloud by name and tags, and import them rather than create duplicates.
- Missing resources need recreating.
- I also check the state bucket's versions to see the last state actually written.

Prevention:
- Concurrency settings so deploy jobs queue rather than cancel each other.
- No one cancels an apply mid-run.
- Runners get time to shut down gracefully, so Terraform can release its lock and save state.
- An alert if a lock object is older than, say, 30 minutes.”

</details>

## How it works and why

**Where the lock is.** With the S3 backend and `use_lockfile = true`, Terraform creates a lock object named after the state key with `.tflock` appended. It writes it with a conditional request, so a second writer gets `412 PreconditionFailed`, and deletes it when the run ends normally. The S3 backend docs list `s3:GetObject`, `s3:PutObject` and `s3:DeleteObject` on the `.tflock` object as required permissions.
- On a hard kill (`SIGKILL`, a runner VM terminated), the delete never happens and the lock stays.
- On a graceful stop (`SIGINT`), Terraform tries to finish safely and release the lock.

Other backends have the same pattern with different storage: Azure Blob leases, GCS lock objects, and the deprecated DynamoDB items.

**`force-unlock`.** The Terraform docs:
- `force-unlock` doesn't modify infrastructure; it removes the lock;
- it requires the lock ID, which acts as a nonce so the unlock targets the right lock;
- use it only for your own lock when automatic unlocking failed, because unlocking while someone else holds the lock allows multiple writers.

**What a killed apply leaves behind.**

| Left behind | How you see it | Fix |
| --- | --- | --- |
| Lock object | Every run: `Error acquiring the state lock` | Verify holder is dead, `force-unlock <ID>` |
| Resource created but not in state | Plan wants to create something that already exists (or fails with “already exists”) | `import` it ([P-027](P-027-terraform-import-blocks.md)) |
| Resource deleted but still in state | Plan shows it will be created again | Usually let Terraform recreate it, or check why it was deleted |
| Partially configured resource | Plan shows in-place updates | Apply after review |

**Prevention.**
- **CI concurrency.** One deploy job per state at a time, queued, never `cancel-in-progress` for apply jobs.
- **Graceful termination.** Runner shutdown sends `SIGINT` or `SIGTERM` and waits.
- **Lock age alert.** Alert when the `.tflock` object is older than your longest normal apply.
- **Least privilege.** Only pipelines and a break-glass role can delete `.tflock` objects, so `force-unlock` isn't something anyone can do casually.

```mermaid
sequenceDiagram
  box rgb(219,234,254) CI runner (killed)
    participant A as terraform apply
  end
  box rgb(237,233,254) S3 backend
    participant L as key.tflock
    participant S as key (state)
  end
  box rgb(220,252,231) Engineer
    participant E as terraform plan / force-unlock
  end
  A->>L: PutObject (conditional) → lock held
  A->>A: creating resources...
  Note over A: kill -9: no unlock, no final state write
  E->>L: PutObject (conditional)
  L-->>E: 412 PreconditionFailed → "Error acquiring the state lock"
  E->>E: verify holder is dead (job, runner, process)
  E->>L: force-unlock <exact ID> → lock deleted
  E->>S: plan: look for orphaned or missing resources
```

## Worked example

**A real stuck lock on an S3-compatible backend.** This used Terraform 1.15.6, with LocalStack 3.8 on `127.0.0.1` standing in for S3; it was removed afterwards. The resource's provisioner sleeps for 60 seconds, so the apply holds the lock long enough to kill it.

```hcl
terraform {
  backend "s3" {
    bucket       = "tfstate"
    key          = "payments/prod/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
    # lab-only settings for a local S3 endpoint:
    endpoints                   = { s3 = "http://127.0.0.1:14566" }
    use_path_style              = true
    skip_credentials_validation = true
    skip_requesting_account_id  = true
    skip_metadata_api_check     = true
  }
}
resource "terraform_data" "app" {
  input            = "v1"
  triggers_replace = timestamp()
  provisioner "local-exec" { command = "sleep 60" }
}
```

Start an apply, then kill the Terraform process with `kill -9 <pid>` while it is creating the resource:

```text
objects while running:  payments/prod/terraform.tfstate.tflock
objects after kill -9:  payments/prod/terraform.tfstate.tflock      <- still there

lock object content:
{
  "ID": "e963f1de-6754-020c-f3db-6022bdd2c146",
  "Operation": "OperationTypeApply",
  "Who": "you@laptop",
  "Version": "1.15.6",
  "Created": "2026-12-22T14:11:33.250364509Z",
  "Path": "tfstate/payments/prod/terraform.tfstate"
}
```

The next plan, from anyone:

```text
Error: Error acquiring the state lock
Error message: operation error S3: PutObject, https response error
StatusCode: 412, ... api error PreconditionFailed: At least one of the pre-conditions you
specified did not hold
Lock Info:
  ID:        e963f1de-6754-020c-f3db-6022bdd2c146
  Operation: OperationTypeApply
  ...
```

Unlocking, wrong ID first:

```text
$ terraform force-unlock -force 00000000-wrong-id
Failed to unlock state: lock ID '00000000-wrong-id' does not match the existing lock ID 'e963f1de-6754-020c-f3db-6022bdd2c146'
$ terraform force-unlock -force e963f1de-6754-020c-f3db-6022bdd2c146
Terraform state has been successfully unlocked!
```

Then the plan:

```text
  # terraform_data.app will be created
Plan: 1 to add, 0 to change, 0 to destroy.
```

No state object was ever written: the killed apply died before saving. With real cloud resources, anything it had already created would now be created a second time. Check for existing objects first and import them. (The `Who` value showed a real user and host; it's replaced with a placeholder here.)

## What changes if…

**Follow-up:** “The Lock Info says `Who: alex@laptop`, created 40 minutes ago, operation apply. Alex is in a meeting. Unlock?”

<details>
<summary>Answer</summary>

Not yet. A laptop apply could still be running: a large change, a slow database modification, or a prompt waiting for “yes”.

1. **Message Alex** and their team channel.
2. **Check the cloud audit log** (CloudTrail on AWS) for API calls from Alex's identity in the last few minutes. Activity means it's live.
3. **Check whether the state object** was modified recently.

If it's clearly dead, say no API calls for 30 minutes, the laptop closed and no reply, unlock with the exact ID, then plan carefully for orphans. Record what you did in the team channel.

Longer term, production applies shouldn't run from laptops at all. A pipeline with an audit trail removes this guesswork.

**Common mistake:** `force-unlock` because “it's been a while”. A long-running apply on a database can legitimately take 40 minutes. Unlocking under it and applying again can apply two conflicting changes at once.

</details>

## Practice and references

**Exercise:** With any local backend, hold a lock with a long `local-exec` sleep. Kill the Terraform process gently with `kill -INT <pid>`, not `kill -9`, then check whether the lock remains and what the next plan shows.

<details>
<summary>Answer key</summary>

With `SIGINT`, Terraform prints `Interrupt received.` and `Stopping operation...`, stops the provisioner, and exits. In a real run it exited about 2 seconds later with `Error running command 'sleep 60': signal: killed`. It saved state and released the lock: the next plan acquired the lock straight away and showed `terraform_data.app is tainted, so must be replaced` and `Plan: 1 to add, 0 to change, 1 to destroy.` The partly created resource was recorded as tainted, not lost.

Compare with `kill -9`. On remote backends like S3, the `.tflock` object stays until `force-unlock`, as in the worked example. The lesson: give CI jobs a graceful-termination window, so Terraform can release the lock and save state.

Runs locally with no cost.

</details>

**References**

- Official: [State locking](https://developer.hashicorp.com/terraform/language/state/locking) — Reading goal: learn when locks are taken and the warnings on force-unlock.
- Official: [terraform force-unlock](https://developer.hashicorp.com/terraform/cli/commands/force-unlock) — Reading goal: use the lock ID correctly.
- Official: [Backend type: s3](https://developer.hashicorp.com/terraform/language/backend/s3) — Reading goal: see `use_lockfile`, the `.tflock` object and its IAM permissions.
- Official: [CloudTrail event history](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html) — Reading goal: check whether a lock holder is still making API calls.
- Study: [Import resources overview](https://developer.hashicorp.com/terraform/language/import) — Reading goal: adopt resources a killed apply created but didn't record.

**Related:** [F-026 Terraform state and locking](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md) · [P-027 import blocks](P-027-terraform-import-blocks.md)
