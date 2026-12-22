# F-003 · From Terraform clone to proven infrastructure

> “I’ve handed you a Terraform repository and an empty sandbox. Take me from cloning it to proving the infrastructure works.”

**ID:** F-003 · **Band:** Foundations · **Technology:** Terraform · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You prove **who and where** you are (identity, account, region) and **where state will live** before running anything that can change infrastructure.
- You use the safe sequence `init → fmt → validate → plan -out → review → apply <planfile>`, and you can explain why the saved plan matters and why it is sensitive.
- “Works” means a **smoke test against the real resource**, not just “apply completed”. You finish by protecting state and cleaning up deliberately.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start by reading the README and the `versions.tf` and backend block. Then I know which Terraform and provider versions it expects and where it stores state.

Then I sign in with short-lived credentials, for example AWS IAM Identity Center. I confirm with `aws sts get-caller-identity` that I'm in the sandbox account and the right region. Applying to the wrong account is the classic expensive mistake.

Next, `terraform init` downloads providers using the committed lock file and connects to the backend. `terraform fmt -check` and `terraform validate` catch style and syntax errors without touching the cloud.

Then `terraform plan -out=tfplan`. I read it carefully: what's created, changed or destroyed, and does the count match what I expect in an empty sandbox? Everything should be a create. I apply exactly that reviewed plan with `terraform apply tfplan`.

To prove it works I read the outputs and test the resource itself, for example writing and reading an object in the bucket it created, and checking that encryption and versioning are really on.

The plan file and the state can contain secrets in clear text, so neither goes into Git or a chat. When I'm done, I run a destroy plan, review it, apply it and confirm nothing is left.”

</details>

## How it works and why

**1. Read before you run.** Three files tell you most of what you need:
- `versions.tf` (or a `terraform {}` block) holds `required_version` and `required_providers`. Version constraints stop you from running a newer Terraform or provider that behaves differently.
- `.terraform.lock.hcl` is the dependency lock file. HashiCorp recommends committing it so every run selects the same provider versions and checksums. If `init` wants to change it, that is a code-review event, not something to commit blindly.
- The `backend` block decides where state is stored. No backend means **local state** in `terraform.tfstate` on your laptop. That is fine for a personal throwaway, but it is lost if your laptop dies and can't be shared with a team.

**2. Identity, account and region.** Terraform uses whatever credentials the provider finds. For AWS that means environment variables, a named profile, or single sign-on (SSO) credentials. Prefer short-lived SSO credentials over long-lived access keys. Prove the target before planning. `aws sts get-caller-identity` returns the account ID and the principal's Amazon Resource Name (ARN). Compare it with the sandbox account you were given. Check the region in the provider block or `AWS_REGION`.

**3. `terraform init`.** This installs providers into `.terraform/`, checks them against the lock file and configures the backend. If the backend is remote (for example an S3 bucket), init also tests access to it.

**4. `fmt` and `validate`.** `terraform fmt -check -recursive` exits non-zero if files are not in canonical format, so it works as a CI gate. `terraform validate` checks syntax and internal consistency, such as wrong argument names or type errors, without calling cloud APIs. Neither proves the plan is safe.

**5. Saved plan.** `terraform plan -out=tfplan` refreshes state against reality, compares it with your code and saves the exact proposed actions. Then `terraform show tfplan` lets you review them. `terraform apply tfplan` executes *that* plan without prompting. This closes the gap where a fresh plan at apply time could differ from the one you reviewed. If state changed since the plan was made, Terraform refuses to apply the stale plan and you must plan again.

**Why plan files are sensitive.** HashiCorp's plan documentation warns that a saved plan contains the full configuration, the planned changes and all input variables. Any sensitive data in it is stored **in cleartext, even if it is hidden in terminal output**. State has the same property: resource attributes such as initial database passwords end up there. So:
- add `*.tfplan`, `*.tfstate*` and `.terraform/` to `.gitignore`;
- never paste plan JSON into tickets or chats;
- in CI, keep plan artifacts private and short-lived.

**6. Apply, outputs, smoke test.** “Apply complete!” only means the provider's API calls succeeded. A smoke test checks the behaviour you actually need. Can the application reach the database? Does the endpoint return HTTP 200? Is encryption actually on?

**7. Protect state.** For a shared sandbox, use a remote backend. With S3, the backend documentation recommends enabling **bucket versioning** so state can be recovered after accidental deletion. It also supports `encrypt = true` and native locking with `use_lockfile = true`. The older DynamoDB-table locking option is marked deprecated in current docs. Locking stops two people from applying at once and corrupting state.

**8. Clean up.** `terraform plan -destroy -out=destroy.tfplan` makes a destroy plan you can review like any other. Resources created outside Terraform (for example objects uploaded during the smoke test) can block deletion, so remove them first.

The sequence below starts at the blue setup steps on the left. Amber boxes are gates where you stop if the answer is wrong. Green boxes are the proof steps, and red is the deliberate cleanup.

```mermaid
flowchart LR
  Clone["Clone and read<br/>versions, lock file, backend"] -->|Then| Id{"Right account<br/>and region?"}
  Id -->|No| Fix["Stop: fix profile or region"]
  Id -->|Yes| Init["terraform init"]
  Init -->|Then| Static["fmt -check, validate"]
  Static -->|Then| Plan["plan -out=tfplan"]
  Plan -->|terraform show| Review{"Only expected creates?"}
  Review -->|No| Fix
  Review -->|Yes| Apply["apply tfplan"]
  Apply -->|Read outputs| Smoke["Smoke test the real resource"]
  Smoke -->|When finished| Destroy["plan -destroy, review, apply"]
  classDef setup fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class Clone,Init,Static,Plan setup
  class Id,Review gate
  class Apply,Smoke good
  class Fix,Destroy stop
```

## Worked example

**Assumptions:** Terraform 1.10 or newer (current docs are for v1.17), AWS CLI v2, Bash, an AWS sandbox account reachable through an IAM Identity Center profile called `sandbox`. The repository creates one S3 bucket with versioning and default encryption, and outputs its name. Account IDs and output are illustrative placeholders. S3 storage and request charges for a tiny test are normally negligible, but check your organisation's sandbox rules.

```hcl
# versions.tf (excerpt)
terraform {
  required_version = ">= 1.10.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  backend "s3" {
    bucket       = "tfstate-sandbox-123456789012"  # created once by the platform team, versioning ON
    key          = "training/f003/terraform.tfstate"
    region       = "eu-west-1"
    encrypt      = true
    use_lockfile = true                            # S3-native state locking
  }
}
```

```bash
git clone https://github.com/<your-org>/<training-repo>.git && cd <training-repo>
aws sso login --profile sandbox
export AWS_PROFILE=sandbox AWS_REGION=eu-west-1
aws sts get-caller-identity --query '[Account,Arn]' --output text
# 123456789012  arn:aws:sts::123456789012:assumed-role/AWSReservedSSO_Sandbox_.../you   <- sandbox account: OK

terraform version            # matches required_version?
terraform init               # "Terraform has been successfully initialized!"
git status --short           # lock file unchanged? If .terraform.lock.hcl changed, stop and ask why
terraform fmt -check -recursive && terraform validate
terraform plan -out=tfplan
terraform show tfplan | tail -3
# Plan: 4 to add, 0 to change, 0 to destroy.     <- empty sandbox: only adds expected
terraform apply tfplan
terraform output -raw bucket_name
```

**Smoke test (proves behaviour, not just creation):**

```bash
B=$(terraform output -raw bucket_name)
aws s3api get-bucket-versioning --bucket "$B"                 # expect "Status": "Enabled"
aws s3api get-bucket-encryption --bucket "$B" \
  --query 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault.SSEAlgorithm'
echo "smoke $(date -u +%FT%TZ)" > smoke.txt
aws s3 cp smoke.txt "s3://$B/smoke.txt" && aws s3 cp "s3://$B/smoke.txt" - # prints the line back
```

**Clean up safely:**

```bash
aws s3api delete-objects --bucket "$B" --delete "$(aws s3api list-object-versions --bucket "$B" \
  --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}' --output json)"   # versioned bucket: remove versions
terraform plan -destroy -out=destroy.tfplan && terraform show destroy.tfplan | tail -1
# Plan: 0 to add, 0 to change, 4 to destroy.
terraform apply destroy.tfplan
rm -f tfplan destroy.tfplan smoke.txt
```

**What can go wrong.** `init` fails with `AccessDenied` on the state bucket: your role cannot read the backend. Fix the access rather than switching to local state silently. A plan that shows `destroy` in an “empty” sandbox means the state key is shared with someone else's stack. Stop and check `key`. Deleting a versioned bucket fails while object versions or delete markers remain. Delete markers need the same treatment as the `Versions` shown above.

## What changes if…

**Follow-up:** “Your teammate wants to run the same code from CI. What changes?”

<details>
<summary>Worked answer</summary>

The sequence stays the same, but identity and artifacts change. CI should authenticate with a short-lived federated identity. GitHub Actions OpenID Connect (OIDC) into an IAM role scoped to the sandbox is one example. It should not use stored access keys. The pipeline runs `plan -out` in one job, publishes the plan for human review, and applies **that exact plan file** after approval. The plan artifact is sensitive, so restrict who can download it and expire it quickly. The remote backend with locking becomes mandatory, because a laptop and CI may now run concurrently.

**Common mistake:** running `terraform apply -auto-approve` in CI without a saved plan. The apply then makes a *new* plan that nobody reviewed, which might differ from what was approved if state or code changed in between. Fix it by applying the reviewed plan file, and by using `plan -detailed-exitcode` (exit code 2 means changes present) to drive the approval gate.

</details>

## Practice and references

**Exercise:** Without any cloud account, write a configuration that uses only the built-in `terraform_data` resource and an `output`. Run `init`, `fmt -check`, `validate`, `plan -out=tfplan`, `show -json tfplan`, `apply tfplan`, then `apply tfplan` a second time.

<details>
<summary>Answer key</summary>

The first apply succeeds. The second apply of the same plan file fails, because state has changed since that plan was created. Terraform will not apply a stale saved plan. `terraform show -json tfplan` lets you see the planned values, including variable values, in plain text, which demonstrates why plan files are sensitive. A local `terraform.tfstate` appears; add it to `.gitignore`.

</details>

**References**

- Official: [terraform plan command reference](https://developer.hashicorp.com/terraform/cli/commands/plan) — Reading goal: find the `-out` warning that saved plans store sensitive data in cleartext, and the `-detailed-exitcode` meanings.
- Official: [Backend type: s3](https://developer.hashicorp.com/terraform/language/backend/s3) — Reading goal: confirm `use_lockfile`, `encrypt`, the versioning recommendation and that DynamoDB locking is deprecated.
- Official: [Dependency lock file](https://developer.hashicorp.com/terraform/language/files/dependency-lock) — Reading goal: learn why `.terraform.lock.hcl` belongs in version control.
- Study: [Manage sensitive data in your configuration](https://developer.hashicorp.com/terraform/language/manage-sensitive-data) — Reading goal: list which artifacts can hold secrets and the options (ephemeral values, write-only arguments) that keep them out of state.


**Related:** [F-026 Terraform state and locking](F-026-terraform-state-remote-backend-and-locking.md) · [F-028 read a Terraform plan](F-028-read-a-terraform-plan-update-versus-replace.md) · [F-027 variables, locals and outputs](F-027-terraform-variables-locals-outputs-and-precedence.md)
