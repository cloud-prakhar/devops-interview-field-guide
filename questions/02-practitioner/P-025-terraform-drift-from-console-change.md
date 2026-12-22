# P-025 · Terraform wants to undo a console hotfix: handling drift

> “During last night's incident, someone raised a service's memory limit in the console. This morning a routine pull request's plan shows Terraform will change it back. The pull request didn't touch that resource. What's going on, and what do you do before anyone clicks apply?”

**ID:** P-025 · **Band:** Practitioner · **Technology:** Terraform · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You recognise **drift**: the real object no longer matches the code, so Terraform plans to put the code's value back.
- You **don't apply** the plan as it stands, because that would roll back a production hotfix. Nor do you silence the change.
- You find out **who changed what and why** from audit logs and the incident record, then decide between:
  - **codifying** the change: update the code so the plan is clean;
  - **reverting it deliberately.**
- You know `plan -refresh-only` and when to use it, and that `ignore_changes` is for attributes legitimately managed elsewhere, not for hiding drift.
- You prevent repeats with scheduled drift detection, break-glass rules, and an incident checklist item that says “codify manual changes”.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“That's drift. Terraform refreshes every resource on each plan, sees the memory limit is 256 where the code says 128, and plans an in-place update back to 128. The pull request didn't cause it; any plan on that state would show it.

First, I'd stop the apply: mark the pull request blocked and tell the team. Applying would quietly undo last night's fix.

Then I'd confirm what changed and why:
- the incident ticket;
- the audit trail (CloudTrail event history on AWS keeps 90 days of management events);
- the person who made the change.

If the new value is the right one going forward, I'd codify it: a small separate pull request setting memory to 256. Its plan should show ‘No changes’, which proves code and reality match again. The original pull request then rebases with a clean plan. If the hotfix was temporary, we revert it deliberately, in a reviewed change, at a safe time.

`terraform plan -refresh-only` is useful to see just the drift, without the code's proposed changes. I wouldn't use `ignore_changes` here; that's for attributes another system owns, like an autoscaler's desired count.

To prevent repeats: run a scheduled plan that alerts on drift, and add ‘codify any manual change’ to the incident close-out checklist.”

</details>

## How it works and why

**Why the plan shows a change you didn't make.** Before planning, Terraform refreshes state by reading each real object. It then compares three things:
- the **code** (desired);
- the **refreshed state** (actual);
- the **previous state.**

If the actual value differs from the code, it plans to make reality match the code. Terraform has no idea the difference was a deliberate fix.

**Two views of the same drift.**
- A normal `terraform plan` shows the **action** Terraform would take: `~ memory = 256 -> 128`. That's the revert.
- `terraform plan -refresh-only` shows only **what changed outside Terraform**: `memory = 128 -> 256`, under “Objects have changed outside of Terraform”. The docs describe refresh-only mode as a way to reconcile state with changes made outside Terraform, for example while responding to an incident. Applying a refresh-only plan updates state, not infrastructure. But the code still says 128, so the next normal plan reverts again. Codifying is what fixes it.

**Choices.**

| Option | When | Result |
| --- | --- | --- |
| Codify: change the code to the new value | The hotfix should stay | Plan shows “No changes”; code is the truth again |
| Revert deliberately | The hotfix was temporary or wrong | Planned, reviewed change at a safe time |
| `ignore_changes` on that attribute | Another system legitimately owns it (autoscaler, external controller) | Terraform stops managing that attribute |
| Apply as-is | Never by accident | Silently undoes production changes |

**Finding who changed it.** Use the provider's audit log:
- **AWS:** CloudTrail event history, which keeps 90 days of management events for each Region;
- **Azure:** the Activity Log;
- **Google Cloud:** Cloud Audit Logs.

Match the event to the incident ticket. Evidence beats guessing.

**Preventing it.**
- **A scheduled plan.** Run `plan -detailed-exitcode` nightly; exit code 2 means drift and raises an alert. HCP Terraform health assessments offer drift detection as a feature.
- **Narrow console write access** in production, with a break-glass role that's logged and reviewed.
- **Incident close-out step:** “Any manual change is codified or reverted.”

```mermaid
sequenceDiagram
  box rgb(254,226,226) Incident (last night)
    participant Op as On-call engineer
  end
  box rgb(219,234,254) Cloud
    participant R as Real resource
  end
  box rgb(220,252,231) Terraform (this morning)
    participant P as terraform plan
    participant C as Code (memory=128)
  end
  Op->>R: console: memory 128 → 256
  P->>R: refresh: read actual (256)
  P->>C: compare with desired (128)
  P-->>P: plan "~ memory 256 -> 128" (revert!)
  Note over P,C: Stop. Find the change, then codify (code=256) or revert deliberately
```

## Worked example

**Reproducing drift locally** with the Docker provider (real run: Terraform 1.15.6, `kreuzwerker/docker` v3.9.0). A container stands in for the cloud service.

```hcl
terraform {
  required_providers {
    docker = { source = "kreuzwerker/docker", version = "~> 3.0" }
  }
}
provider "docker" {}

resource "docker_image" "alpine" {
  name         = "alpine:3.20"
  keep_locally = true
}

resource "docker_container" "api" {
  name    = "p025-api"
  image   = docker_image.alpine.image_id
  command = ["sleep", "3600"]
  restart = "unless-stopped"
  memory  = 128
}
```

After `terraform apply`, simulate the console hotfix outside Terraform:

```text
$ docker update --restart=always --memory=256m --memory-swap=512m p025-api
```

A normal plan proposes to revert it:

```text
$ terraform plan
  # docker_container.api will be updated in-place
  ~ resource "docker_container" "api" {
      ~ memory      = 256 -> 128
      - memory_swap = 512 -> null
      ~ restart     = "always" -> "unless-stopped"
        # (47 unchanged attributes hidden)
    }
Plan: 0 to add, 1 to change, 0 to destroy.
```

A refresh-only plan shows the drift itself:

```text
$ terraform plan -refresh-only
Note: Objects have changed outside of Terraform
  # docker_container.api has changed
  ~ resource "docker_container" "api" {
      ~ memory      = 128 -> 256
      ~ memory_swap = 256 -> 512
      ~ restart     = "unless-stopped" -> "always"
      ...
```

(The refresh-only output also listed some empty collections, such as `dns = []`, which the provider fills in on read. They are noise, not drift.)

Codify the hotfix by setting `restart = "always"`, `memory = 256` and `memory_swap = 512` in the code:

```text
$ terraform plan
No changes. Your infrastructure matches the configuration.
```

Cleaned up with `terraform destroy`; the container is gone.

**The same on AWS** (illustrative plan line, not from a real account): an Amazon ECS task definition's memory or a security group rule added in the console appears the same way. Expect `~` for updatable attributes. Some attributes force replacement (`-/+`), which makes blindly applying even more dangerous.

## What changes if…

**Follow-up:** “The team proposes adding `lifecycle { ignore_changes = all }` to the resource so incidents never cause this again. Good idea?”

<details>
<summary>Answer</summary>

No.

`ignore_changes = all` means Terraform stops updating that resource after creation, so the code no longer describes reality. Future intentional changes in code are silently ignored, and you lose drift detection for security-relevant settings like ports and encryption.

Use `ignore_changes` narrowly, for specific attributes that another system legitimately owns. Good examples are `desired_count` managed by an autoscaler, or tags added by a central tagging service. For incident changes, the fix is process: codify or revert after each incident, plus nightly drift detection.

**Common mistake:** treating drift as noise to suppress. Drift is information: either the code is out of date, or someone changed production without review. Both need a decision.

</details>

## Practice and references

**Exercise:** Reproduce the drift lab above with Docker. Then, instead of codifying, run `terraform apply -refresh-only`, and run a normal `terraform plan` afterwards. What does the second plan show, and why?

<details>
<summary>Answer key</summary>

`apply -refresh-only` updates **state** to record memory 256 and restart `always`, and changes nothing real.

The next normal plan still shows `~ memory = 256 -> 128` and `~ restart = "always" -> "unless-stopped"`. The code still says 128, and normal plans always move reality toward the code. Refresh-only fixes Terraform's records, not the disagreement. Only changing the code, or reverting reality, ends it.

Runs locally; `terraform destroy` afterwards removes the container. No cloud cost.

</details>

**References**

- Official: [terraform plan: planning modes](https://developer.hashicorp.com/terraform/cli/commands/plan) — Reading goal: understand refresh-only mode and `-detailed-exitcode` for drift checks.
- Official: [lifecycle: ignore_changes](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle) — Reading goal: see what `ignore_changes` is meant for.
- Official: [CloudTrail event history](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/view-cloudtrail-events.html) — Reading goal: find who changed a resource in the last 90 days.
- Official: [HCP Terraform health assessments](https://developer.hashicorp.com/terraform/cloud-docs/workspaces/health) — Reading goal: see how managed drift detection works.
- Study: [Docker provider docker_container resource](https://registry.terraform.io/providers/kreuzwerker/docker/latest/docs/resources/container) — Reading goal: reproduce drift locally with a container.

**Related:** [F-028 read a Terraform plan](../01-foundations/F-028-read-a-terraform-plan-update-versus-replace.md) · [F-026 Terraform state and locking](../01-foundations/F-026-terraform-state-remote-backend-and-locking.md)
