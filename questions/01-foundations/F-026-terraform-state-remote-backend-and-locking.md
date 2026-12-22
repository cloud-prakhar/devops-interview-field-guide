# F-026 · Terraform state, remote backends and locking

> “What is Terraform state, why shouldn't it live on your laptop, and what happens when two people run apply at the same time?”

**ID:** F-026 · **Band:** Foundations · **Technology:** Terraform · **Style:** Concept · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Reliability, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **State is Terraform's record** of which real objects belong to which resources in your code. Terraform compares code, state and reality to decide what to change.
- **Local state is fine alone, wrong for teams.** It can't be shared, is lost with the laptop, and holds secrets in plain text.
- A **remote backend** stores state centrally with access control, versioning for recovery and **locking**, so only one write happens at a time.
- You know what a **lock error** looks like, that `-lock-timeout` waits, and that `force-unlock` is only for your own stuck lock.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“State is the file where Terraform records which real objects it manages: the mapping from `aws_s3_bucket.logs` in my code to an actual bucket, plus its attributes. On every plan, Terraform refreshes that state against the real world and compares it with the code to work out what to create, change or destroy.

By default state is a local `terraform.tfstate` file. That's fine for a personal experiment, but not for a team. Others can't see it, it disappears with my laptop, and it can hold secrets like database passwords in plain text.

So teams use a remote backend: an S3 bucket, an Azure storage account, a Google Cloud Storage bucket or HCP Terraform. I'd set three things on it:
- access limited to the people and pipelines that need it;
- versioning, so we can recover an older state;
- encryption.

The backend should also lock. If I'm applying and a colleague starts an apply on the same state, theirs fails with ‘Error acquiring the state lock’ instead of both writing at once and corrupting it. They can retry, or use `-lock-timeout` to wait. `force-unlock` is only for clearing a lock that's stuck from my own crashed run, never someone else's.”

</details>

## How it works and why

**What state is for.** Terraform's docs say it uses state to map real-world resources to your configuration, keep track of metadata and improve performance for large infrastructures. Before an operation it refreshes state from the real objects. It expects a one-to-one mapping between resource instances in code and remote objects.

**What's inside.** State is JSON. It contains:
- a format `version`;
- the `terraform_version` that wrote it;
- a `serial` that increases with each write;
- a `lineage` that identifies this state's history;
- every resource with its attributes.

Those attributes can include secrets, such as an initial database password, which is why state needs protection.

**Local versus remote.**

| | Local state | Remote backend (S3, azurerm, gcs, HCP Terraform) |
| --- | --- | --- |
| Shared with team and CI | No | Yes |
| Survives a lost laptop | No | Yes, with versioning for older copies |
| Access control | File permissions | IAM / role-based access |
| Locking | Yes, for one machine only | Yes, where the backend supports it |
| Good for | Personal experiments | Anything shared |

**Locking.** If the backend supports it, Terraform locks state for every operation that could write it. If it can't get the lock, it stops. Options:
- `-lock-timeout=60s` retries for that long before giving up;
- `-lock=false` disables locking (not recommended);
- `terraform force-unlock LOCK_ID` removes a lock. The docs warn to use it only when your own automatic unlock failed, because unlocking someone else's active run allows two writers.

**Backends that lock.**
- **S3:** the backend supports locking with `use_lockfile = true`. DynamoDB-based locking is deprecated and will be removed in a future minor version. HashiCorp strongly recommends enabling bucket versioning.
- **Azure Blob Storage:** the `azurerm` backend supports locking natively.
- **Google Cloud Storage:** the `gcs` backend supports locking, with Object Versioning recommended.

The diagram shows two runs against one remote state. Blue is the run that holds the lock; amber is the one that must wait.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Engineer A
    participant A as terraform apply
  end
  box rgb(237,233,254) Remote backend
    participant L as Lock
    participant S as State
  end
  box rgb(254,243,199) Engineer B
    participant B as terraform apply
  end
  A->>L: acquire lock (granted)
  A->>S: read state, plan, apply
  B->>L: acquire lock
  L-->>B: Error acquiring the state lock (or wait with -lock-timeout)
  A->>S: write new state (serial +1)
  A->>L: release lock
  B->>L: retry: granted
  B->>S: read NEW state, plan against it
```

## Worked example

**A real lock conflict, no cloud account needed** (Terraform 1.15.6, local backend). The `terraform_data` resource is built in. A `local-exec` provisioner that sleeps keeps the first apply, and its lock, busy for 20 seconds.

```hcl
terraform {
  required_version = ">= 1.5.0"
}

variable "release" {
  type    = string
  default = "v1"
}

# Built-in resource: no cloud account needed. The provisioner sleeps to hold the state lock.
resource "terraform_data" "app" {
  input            = var.release
  triggers_replace = var.release
  provisioner "local-exec" {
    command = "sleep 20"
  }
}

output "release" {
  value = terraform_data.app.output
}
```

Start one apply in the background, then a second one five seconds later:

```text
$ terraform apply -auto-approve &          # holds the lock for ~20 s
$ terraform apply -auto-approve -var release=v2

Error: Error acquiring the state lock

Error message: resource temporarily unavailable
Lock Info:
  ID:        6e9998e0-a1ff-4ec6-e1cb-9e3bd43730c4
  Path:      terraform.tfstate
  Operation: OperationTypeApply
  Who:       you@laptop
  Version:   1.15.6
  ...
For most commands, you can disable locking with the "-lock=false"
flag, but this is not recommended.
```

The `Who` field showed a real user and host name; it is replaced with a placeholder here.

With `-lock-timeout`, the second run waits instead of failing:

```text
$ terraform apply -auto-approve -var release=v5 -lock-timeout=60s
  ~ release = "v4" -> (known after apply)          # planned against the state the first run just wrote
Apply complete! Resources: 1 added, 0 changed, 1 destroyed.
# exit 0 after 32 s: about 12 s waiting for the lock, then its own 20 s apply
```

Peeking at the state file afterwards (read-only):

```text
{'version': 4, 'terraform_version': '1.15.6', 'serial': 6} lineage set: True resources: [('terraform_data', 'app')]
$ terraform state list
terraform_data.app
```

**A typical team backend on AWS** (names are placeholders; the bucket is created once by a platform team with versioning on):

```hcl
terraform {
  backend "s3" {
    bucket       = "tfstate-123456789012"
    key          = "payments/prod/terraform.tfstate"
    region       = "eu-west-1"
    encrypt      = true
    use_lockfile = true
  }
}
```

## What changes if…

**Follow-up:** “Your pipeline was cancelled mid-apply. Now every run fails with a lock error showing the CI runner as `Who`. What do you do?”

<details>
<summary>Answer</summary>

1. **Make sure nothing is still running.** Check that the cancelled job's process is really gone: the runner is terminated and no apply is still in progress.
2. **Release the lock.** Once it is truly stuck, run `terraform force-unlock <LOCK_ID>` with the ID from the error message.
3. **Run a fresh plan.** The interrupted apply may have created some resources without recording all of them. The plan shows what Terraform now thinks is missing or different. If something was created but not recorded, import it instead of letting Terraform create a duplicate.

To prevent a repeat, don't let pipelines cancel an apply job mid-run. Use a concurrency group that queues runs instead of cancelling them.

**Common mistake:** running `force-unlock` the moment a lock error appears. If someone else's apply is genuinely running, you now have two writers, and the state may end up not matching reality.

</details>

## Practice and references

**Exercise:** Reproduce the lock conflict above on your machine. Then run `terraform apply -lock=false` while the first apply is still running, and compare `serial` in `terraform.tfstate` before and after both finish.

<details>
<summary>Answer key</summary>

With `-lock=false`, the second run doesn't wait. It reads state before the first run finished writing, so it plans against old information. Both runs write state, and whichever finishes last wins. The serial still increases, but the final state reflects only one run's view.

In a real run, the first apply (`v6`) replaced the resource. The unlocked second apply (`v7`) read state while the first was mid-way, planned “1 to add, 0 to destroy” and created its own instance. The serial went from 12 to 15, and the final state recorded only `v7`. The `v6` instance the first run created is no longer tracked anywhere.

With real cloud resources, that's how you get objects that exist but aren't tracked, or a state that says something exists when it was replaced. Keep locking on.

It costs nothing: `terraform_data` creates no cloud resources. Delete the folder afterwards.

</details>

**References**

- Official: [State](https://developer.hashicorp.com/terraform/language/state) — Reading goal: learn what state is for and the one-to-one mapping rule.
- Official: [State locking](https://developer.hashicorp.com/terraform/language/state/locking) — Reading goal: see when locks are taken and the warning on `force-unlock`.
- Official: [Backend type: s3](https://developer.hashicorp.com/terraform/language/backend/s3) — Reading goal: configure `use_lockfile`, `encrypt` and bucket versioning; note the DynamoDB deprecation.
- Official: [terraform force-unlock](https://developer.hashicorp.com/terraform/cli/commands/force-unlock) — Reading goal: use the lock ID safely.
- Official: [terraform_data resource](https://developer.hashicorp.com/terraform/language/resources/terraform-data) — Reading goal: use `input` and `triggers_replace` for cloud-free experiments.
- Study: [Backend block configuration overview](https://developer.hashicorp.com/terraform/language/backend) — Reading goal: see the available backend types and why state access needs credentials.

**Related:** [F-003 from Terraform clone to proven infrastructure](F-003-terraform-from-clone-to-proof.md)
