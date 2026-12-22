# F-027 · Terraform variables, locals, outputs and which value wins

> “Explain the difference between variables, locals and outputs in Terraform. Then tell me: if `env` is set in `terraform.tfvars`, in an environment variable and with `-var`, which value does Terraform use?”

**ID:** F-027 · **Band:** Foundations · **Technology:** Terraform · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Variables** are the inputs, **locals** are named values computed inside, and **outputs** are what the module exposes.
- You know the **precedence order**:
  1. command-line `-var` and `-var-file` (later ones win);
  2. then `*.auto.tfvars`;
  3. then `terraform.tfvars`;
  4. then `TF_VAR_` environment variables;
  5. then the default.
- You use `type`, `validation` and `sensitive` to catch mistakes, and you know `sensitive` **hides values from output but not from state**.
- You keep environment differences in **tfvars files** that are reviewed like code.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Variables are the inputs to a module, like function parameters. Locals are named expressions inside the module, for example a name prefix or a common tags map, so I don't repeat logic. Outputs are the return values: they show results after apply, pass values to a parent module, or let other configurations read them through remote state.

For precedence, the command line wins. `-var` and `-var-file` are applied in the order given, so the last one wins. Then come `*.auto.tfvars` files in lexical order, then `terraform.tfvars`, then `TF_VAR_` environment variables, and finally the variable's default. So in your example, `-var` wins.

In practice I'd keep one tfvars file per environment, like `prod.tfvars`, in Git and pass it with `-var-file`, so what goes to production is reviewed. I'd add a `type` and a `validation` block to catch bad input before any API call. I'd mark secrets `sensitive`, remembering that this only hides them in plan and output. They're still in state.”

</details>

## How it works and why

**The three building blocks.**

| Block | Role | Example |
| --- | --- | --- |
| `variable` | Input; set by the caller or a tfvars file | `var.env` |
| `locals` | Internal named expression | `local.name_prefix = "shop-${var.env}"` |
| `output` | Result exposed to the caller, CLI or remote state | `output "bucket_name"` |

**Precedence.** When a root module variable gets values from several places, the Terraform docs list this order, highest first:
1. `-var` and `-var-file` on the command line, in the order provided, plus variables from HCP Terraform;
2. `*.auto.tfvars` and `*.auto.tfvars.json`, in lexical order;
3. `terraform.tfvars.json`;
4. `terraform.tfvars`;
5. environment variables (`TF_VAR_name`);
6. the `default` in the variable block.

A variable with no default and no value makes Terraform prompt, or fail in automation with `-input=false`.

**Types and validation.** A `type` (string, number, bool, list, map, object) rejects wrong shapes. A `validation` block with a `condition` and `error_message` rejects bad values, such as an environment name that isn't `dev`, `staging` or `prod`. Both fail at plan time, before any cloud API call.

**Sensitive values.**
- **`sensitive = true`** on a variable or output hides the value in plan and apply output. The docs are explicit that Terraform **still stores sensitive values in state**.
- **`terraform output -raw` or `-json`** prints sensitive values in plain text.
- **`ephemeral`** is the option to keep a variable out of state and plan files entirely. It comes with restrictions on where the value can be used.

**Where values come from in a team.**
- **Environment-specific values:** `dev.tfvars` and `prod.tfvars`, reviewed in pull requests.
- **Secrets:** not in tfvars files in Git. Use a secret store, or CI secrets exposed as `TF_VAR_` variables, or better, an ephemeral or write-only approach.
- **`*.auto.tfvars`:** loaded automatically, which surprises people. Use these files sparingly and name them clearly.

The diagram shows the order Terraform applies, from the lowest-priority source on the left to the highest on the right. Each source to the right overrides the ones before it.

```mermaid
flowchart LR
  D["default in<br/>variable block"] -->|"overridden by"| E["TF_VAR_env<br/>environment variable"]
  E -->|"overridden by"| T["terraform.tfvars<br/>(.json beats .tfvars)"]
  T -->|"overridden by"| A["*.auto.tfvars<br/>(lexical order)"]
  A -->|"overridden by"| C["-var / -var-file<br/>(last one wins)"]
  classDef low fill:#e5e7eb,stroke:#6b7280,color:#111827
  classDef mid fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef high fill:#dcfce7,stroke:#15803d,color:#14532d
  class D,E low
  class T,A mid
  class C high
```

## Worked example

**Precedence, tested** (Terraform 1.15.6, no providers needed). The configuration:

```hcl
variable "env" {
  type    = string
  default = "from-default"
  validation {
    condition     = can(regex("^[a-z-]+$", var.env))
    error_message = "env must be lowercase letters and dashes."
  }
}

variable "db_password" {
  type      = string
  sensitive = true
  default   = "not-a-real-secret"
}

locals {
  name_prefix = "shop-${var.env}"
  common_tags = { env = var.env, managed_by = "terraform" }
}

output "name_prefix" { value = local.name_prefix }
output "tags"        { value = local.common_tags }
output "db_password" {
  value     = var.db_password
  sensitive = true
}
```

Adding one source at a time and running `terraform plan` (real output, trimmed to the `name_prefix` line):

```text
1 default:                      + name_prefix = "shop-from-default"
2 TF_VAR_env=from-envvar:        + name_prefix = "shop-from-envvar"
3 + terraform.tfvars:            + name_prefix = "shop-from-tfvars"
4 + a.auto.tfvars, b.auto.tfvars: + name_prefix = "shop-from-auto-b"
5 -var-file=prod.tfvars -var env=from-cli:  + name_prefix = "shop-from-cli"
6 -var env=from-cli -var-file=prod.tfvars:  + name_prefix = "shop-from-varfile"
7 -var env=Prod_1:
  Error: Invalid value for variable
  env must be lowercase letters and dashes.
```

Rows 5 and 6 show that the command-line order matters: the last flag wins. Row 4 shows `b.auto.tfvars` beating `a.auto.tfvars` because it's later in lexical order.

**Sensitive is not secret storage:**

```text
$ terraform output
db_password = <sensitive>
name_prefix = "shop-from-auto-b"
...
$ terraform output -raw db_password
not-a-real-secret
$ grep -c "not-a-real-secret" terraform.tfstate
1
```

## What changes if…

**Follow-up:** “A colleague's plan in CI shows `env = "dev"`, but on their laptop the same commit plans `env = "prod"`. Nothing in Git changed. What's going on?”

<details>
<summary>Answer</summary>

Some source outside Git is setting the value on one side. Check, in precedence order:
1. **Flags.** Are CI and the laptop passing different `-var` or `-var-file` flags? Look at the exact command in the pipeline.
2. **Untracked files.** Is there a `*.auto.tfvars` or `terraform.tfvars` on the laptop that's ignored by Git? `git status --ignored` will show it.
3. **Environment.** Is `TF_VAR_env` exported in the laptop shell, or set in CI? Check `env | grep TF_VAR_`.

Fix it by making environment selection explicit, for example `terraform plan -var-file=envs/prod.tfvars`. Don't commit auto-loaded files that differ per person, and fail fast with validation if `env` isn't one of the expected values.

**Common mistake:** assuming the default in the variable block is what's used. Any of five higher-priority sources can override it silently, so always confirm the value in the plan output.

</details>

## Practice and references

**Exercise:** Using the configuration above, predict the result, then run it, for: `TF_VAR_env=x` exported, a `terraform.tfvars.json` containing `{"env": "from-json"}`, and a `terraform.tfvars` containing `env = "from-hcl"`. Which wins and why?

<details>
<summary>Answer key</summary>

`from-json` wins. In the documented order, `terraform.tfvars.json` is above `terraform.tfvars`, and both are above environment variables. The plan shows `name_prefix = "shop-from-json"`.

Remove the JSON file and `from-hcl` wins. Remove both and the environment value `x` is used.

It runs locally with no providers and no cost.

</details>

**References**

- Official: [Input variables](https://developer.hashicorp.com/terraform/language/values/variables) — Reading goal: learn the precedence list, validation, and the note that sensitive values still go to state.
- Official: [Local values](https://developer.hashicorp.com/terraform/language/values/locals) — Reading goal: use locals to avoid repeating expressions.
- Official: [Output values](https://developer.hashicorp.com/terraform/language/values/outputs) — Reading goal: expose values to parents, the CLI and remote state; mark them sensitive.
- Official: [terraform output command](https://developer.hashicorp.com/terraform/cli/commands/output) — Reading goal: note that `-raw` and `-json` print sensitive values in plain text.
- Study: [Manage sensitive data](https://developer.hashicorp.com/terraform/language/manage-sensitive-data) — Reading goal: compare sensitive, ephemeral and write-only approaches.

**Related:** [F-026 Terraform state and locking](F-026-terraform-state-remote-backend-and-locking.md) · [F-003 from Terraform clone to proven infrastructure](F-003-terraform-from-clone-to-proof.md)
