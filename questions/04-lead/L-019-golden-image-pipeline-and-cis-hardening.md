# L-019 · Build a golden image pipeline with CIS hardening and tests

> “Every team builds its own EC2 images by hand, some months old, with different hardening. Auditors want CIS-aligned images, security wants patches within 14 days, and teams don't want their apps broken by surprise. Show me, hands on, the image pipeline you'd build and how images get from build to production.”

**ID:** L-019 · **Band:** Lead · **Technology:** Linux · **Style:** Hands-on · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Security, Reliability · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You build a **pipeline**, not an image:
  1. source base image;
  2. build steps;
  3. hardening;
  4. **tests**;
  5. vulnerability scan;
  6. distribution;
  7. promotion through environments;
  8. retirement of old images.
- You know CIS Benchmarks are **configuration guidelines with levels**. You apply a chosen profile, Level 1 being the usual baseline, and **document deviations** instead of breaking apps silently.
- You **test the hardening**: effective configuration checks, not just “the script ran”. You also run functional and performance smoke tests ([L-018](L-018-latency-regression-after-kernel-upgrade.md)).
- You meet the patch target with a **cadence**: scheduled builds plus emergency rebuilds, and teams consuming “latest approved” through a pointer, not a hard-coded image ID.
- You keep ownership clear: the platform team owns the base, application teams own their layer, and exceptions expire.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run one pipeline per supported OS, owned by the platform team, using EC2 Image Builder or Packer.

The parent is the latest AL2023 AMI from the public Systems Manager parameter. Build components install our agents (SSM, logging, monitoring) and apply hardening. For CIS, the options are:
- Image Builder's CIS hardening components from AWS Marketplace, which enforce CIS Level 1 and are maintained by CIS;
- our own Ansible role mapped to the benchmark.

Either way, we keep a list of deviations with reasons, for example a control that breaks a needed agent.

Then tests, which make the pipeline trustworthy:
- **Hardening checks** that read effective settings, like `sshd -T`, not config files.
- **A boot-and-smoke test:** agents report in, time sync works, a sample app starts.
- **A short performance baseline,** so a kernel regression shows up here, not in production.
- **A vulnerability scan,** with Image Builder's Amazon Inspector integration or a scanner of our choice, failing on critical findings with a fix available.

Distribution shares the AMI to member accounts and Regions. Promotion is a pointer: a Systems Manager parameter like `/platform/ami/al2023/approved` that launch templates resolve at launch. New images go to `candidate`, then dev and staging use them for a week, then we move `approved`.

Cadence: a weekly scheduled build, an emergency build within a day for critical vulnerabilities, and instance refresh so running fleets actually take the new image. Old AMIs are deprecated after 90 days. That's how the 14-day patch target is met by design.”

</details>

## How it works and why

**Pipeline stages.**

| Stage | What happens | Failure means |
| --- | --- | --- |
| Source | Latest vendor base, e.g. the AL2023 AMI from the public parameter `/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64` | Pin to a known-good base and investigate |
| Build | Install agents and common packages; apply hardening | Fix the component |
| Test | Effective-config checks, boot and smoke tests, performance baseline | Image is not published |
| Scan | Vulnerability scan of the built image | Critical fixable findings block release |
| Distribute | Copy to Regions, share with accounts (Organizations or RAM) | Retry; nothing promoted |
| Promote | Move a pointer from `candidate` to `approved` after bake time | Rollback = move the pointer back |
| Retire | Deprecate and later deregister old AMIs | Inventory shows who still uses them |

**EC2 Image Builder.** An image pipeline combines a recipe (parent image plus build components), test components, infrastructure and distribution settings, and a schedule. Components are YAML documents for AWSTOE with phases such as `build`, `validate` and `test`, each made of steps like `ExecuteBash`. Image Builder supports vulnerability scanning with Amazon Inspector.

**CIS Benchmarks.** CIS publishes consensus configuration guidelines per technology. Image Builder's CIS hardening components, which you subscribe to in AWS Marketplace, run a script to enforce CIS Level 1 for supported operating systems; container recipes don't support them. Whatever tool applies the controls, some will conflict with your needs. Keep a short, reviewed list of deviations with the reason and the compensating control.

**Test effective configuration, not intent.** A hardening script that “ran successfully” proves little. Read the effective result: `sshd -T` prints the configuration sshd will really use, after includes and defaults. Order matters: for most keywords sshd uses the **first obtained value**. A drop-in in `sshd_config.d` is read at the `Include` line near the top of the main file, so it wins over later lines in that file.

**Promotion by pointer.** Launch templates can reference a Systems Manager parameter instead of a fixed AMI ID, so updating the parameter changes what new instances launch. Moving `approved` back is the rollback. Instance refresh in Auto Scaling groups then replaces running instances gradually.

The diagram shows the flow. Blue is build, purple is the gate, green is release.

```mermaid
flowchart LR
  B["Base: AL2023 latest<br/>(public SSM parameter)"] -->|"recipe"| C["Build: agents +<br/>CIS L1 hardening"]
  C -->|"test phase"| T{"Effective-config checks,<br/>smoke, perf baseline,<br/>Inspector scan"}
  T -->|"fail"| X["Not published"]
  T -->|"pass"| D["Distribute: Regions,<br/>member accounts"]
  D -->|"pointer: candidate"| S["Dev / staging bake<br/>(1 week)"]
  S -->|"pointer: approved"| P["Production launch templates<br/>+ instance refresh"]
  classDef build fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gate fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef rel fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class B,C build
  class T gate
  class D,S,P rel
  class X bad
```

## Worked example

**A hardening drop-in and its test**, run for real in an `amazonlinux:2023` container with `openssh-server` 9.9p1 installed.

```text
# /etc/ssh/sshd_config.d/50-hardening.conf
PermitRootLogin no
PasswordAuthentication no
X11Forwarding no
MaxAuthTries 4
```

```sh
#!/bin/sh
# Effective sshd settings must match policy; exit non-zero on any mismatch.
fail=0
check() { got=$(sshd -T 2>/dev/null | awk -v k="$1" '$1==k {print $2}')
  if [ "$got" = "$2" ]; then echo "PASS $1 = $got"; else echo "FAIL $1 = $got (want $2)"; fail=1; fi; }
check permitrootlogin no
check passwordauthentication no
check x11forwarding no
check maxauthtries 4
exit $fail
```

Real output, before and after adding the drop-in:

```text
--- before hardening
FAIL permitrootlogin = without-password (want no)
PASS passwordauthentication = no
FAIL x11forwarding = yes (want no)
FAIL maxauthtries = 6 (want 4)
exit=1
--- after hardening
PASS permitrootlogin = no
PASS passwordauthentication = no
PASS x11forwarding = no
PASS maxauthtries = 4
exit=0
```

The image's defaults already disabled password authentication, but allowed root login with keys (`without-password` is the deprecated alias of `prohibit-password`) and X11 forwarding. Because the test reads `sshd -T`, it also catches a later package update that changes defaults or a file that overrides the drop-in.

**The same test as an Image Builder component** (AWSTOE document; the script path is a placeholder):

```yaml
name: platform-hardening-tests
description: Fail the image if effective sshd settings drift from policy
schemaVersion: 1.0
phases:
  - name: test
    steps:
      - name: CheckSshd
        action: ExecuteBash
        inputs:
          commands:
            - sh /opt/platform/tests/harden-test.sh
```

**Pointer-based promotion** (AWS CLI; parameter names and the AMI ID are placeholders):

```text
$ aws ssm put-parameter --name /platform/ami/al2023/candidate --type String \
    --data-type aws:ec2:image --value ami-0abc123example --overwrite
# after a week in dev/staging with no regressions:
$ aws ssm put-parameter --name /platform/ami/al2023/approved --type String \
    --data-type aws:ec2:image --value ami-0abc123example --overwrite
```

Launch templates use `resolve:ssm:/platform/ami/al2023/approved` as the image ID, so new instances pick up the approved AMI without template changes.

## What changes if…

**Follow-up:** “A team says CIS control X breaks their monitoring agent, and they've started building their own unhardened image. How do you handle it?”

<details>
<summary>Answer</summary>

Bring them back to the paved road by fixing the conflict, not by policing:
1. Reproduce the failure in the pipeline's test stage.
2. Check whether the agent can be configured to work with the control.
3. If it can't, add a documented deviation for that control: what, why, compensating control, owner and review date. Apply it to the base image if it's broadly needed, or to a team layer built on top of the base.

Make the shared image the easiest option: fast builds, a clear deviation process, and published test results. Meanwhile, the inventory shows instances not launched from approved images, so drift is visible and can be followed up.

**Common mistake:** treating the benchmark as all-or-nothing. Teams then either break their apps or abandon the shared image. A recorded deviation with a reason and an owner is normal, and auditors expect it.

</details>

## Practice and references

**Exercise:** In an `amazonlinux:2023` container, install `openssh-server`, generate host keys with `ssh-keygen -A`, and run `sshd -T`. Write a hardening drop-in for four settings and a test script that checks the effective values. Then put a conflicting `PermitRootLogin yes` line in a drop-in named `10-team.conf` and rerun the test.

<details>
<summary>Answer key</summary>

The test passes with only your `50-hardening.conf`. With `10-team.conf` containing `PermitRootLogin yes`, `sshd -T` reports `permitrootlogin yes` and the test fails. Drop-ins are included in lexical order, and sshd uses the first value it obtains for most keywords, so `10-` beats `50-`. (Tested on `amazonlinux:2023`, which also ships `50-redhat.conf`; `50-hardening.conf` sorts before it.)

That's why tests must read effective configuration, and why the hardening drop-in should sort early (for example `00-hardening.conf`) or the pipeline should reject other drop-ins that set controlled keywords.

Running the container locally costs nothing; remove it afterwards.

</details>

**References**

- Official: [What is EC2 Image Builder?](https://docs.aws.amazon.com/imagebuilder/latest/userguide/what-is-image-builder.html) — Reading goal: understand recipes, components, tests, scanning and distribution.
- Official: [CIS hardening components](https://docs.aws.amazon.com/imagebuilder/latest/userguide/toe-cis.html) — Reading goal: see what the Marketplace CIS components enforce and their limits.
- Official: [AWSTOE component documents](https://docs.aws.amazon.com/imagebuilder/latest/userguide/toe-use-documents.html) — Reading goal: write build, validate and test phases.
- Official: [AMI public parameters in Parameter Store](https://docs.aws.amazon.com/systems-manager/latest/userguide/parameter-store-public-parameters-ami.html) — Reading goal: find the latest Amazon Linux AMIs by parameter.
- Official: [Create an EC2 launch template](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/create-launch-template.html) — Reading goal: reference an AMI through a `resolve:ssm:` parameter, including one shared from another account.
- Official: [sshd_config(5)](https://man7.org/linux/man-pages/man5/sshd_config.5.html) — Reading goal: learn “first obtained value” and the hardening keywords.
- Study: [CIS Benchmarks](https://www.cisecurity.org/cis-benchmarks) — Reading goal: understand benchmark levels and how they're maintained.
- Study: [Packer introduction](https://developer.hashicorp.com/packer/docs/intro) — Reading goal: compare a tool-agnostic image pipeline.

**Related:** [L-017 fleet OS end of life](L-017-fleet-os-end-of-life-decision.md) · [L-018 latency regression after a kernel upgrade](L-018-latency-regression-after-kernel-upgrade.md) · [F-021 run an app as a systemd service](../01-foundations/F-021-run-an-app-as-a-systemd-service.md)
