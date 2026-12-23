# L-040 · Keep pushing config with Ansible, or move to immutable images?

> “We manage 1,500 Linux servers by running Ansible against them every night. Hosts drift, runs take hours, and last quarter an SSH change locked us out. A group of engineers wants to move to immutable images: bake everything, never change a running server, replace instead. Others say Ansible works and the migration is a year of effort. You own the decision. What do you recommend, for which workloads, and how would you get there?”

**ID:** L-040 · **Band:** Lead · **Technology:** Ansible · **Style:** Decision · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Architecture, Reliability, Security · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Not one answer for the whole fleet.** Stateless, autoscaled workloads suit immutable images. Stateful, long-lived or special hosts (databases, appliances, licensed software, bare metal) often stay mutable, managed in place.
- **Know what each model actually buys:**
  - **Immutable:** a tested artifact, the same everywhere; fast, predictable scale-out; drift eliminated by replacement; less need for SSH into production.
  - **Push:** fast small changes; works for anything you can reach; repairs drift on every run; needs no replace path.
- **Ansible doesn't go away.** It moves to *build time* (Packer's Ansible provisioner, for example) and stays for the mutable estate. Existing roles are reused.
- **Prerequisites for immutable:**
  - a replace mechanism (autoscaling groups with instance refresh, or blue/green);
  - externalised state, config and secrets;
  - an image pipeline with tests and versioning;
  - a patch cadence measured in image rebuilds.
- **A phased, measured migration**, one workload class at a time, with the metrics that motivated it: drift found, time to patch, time to scale out, change failure rate.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd split the fleet by workload rather than pick one model for everything.

For stateless, horizontally scaled services, like web and API tiers and workers behind queues, I'd move to immutable images. The image is built once by a pipeline, tested, versioned, and rolled out by replacing instances, for example with an autoscaling group's instance refresh. That gets us:
- every instance identical, with no drift, because nothing is changed in place;
- scale-out that's fast, because a new instance starts already configured instead of running a long playbook at boot;
- far less reason to SSH into production, which also shrinks the lockout risk we had.

For stateful or special hosts, such as databases, a few legacy systems and anything on bare metal, replacing on every change is risky or impossible. They stay on Ansible push, run in rings with failure thresholds, with drift reports.

Ansible doesn't disappear. Our roles become the build step: Packer's Ansible provisioner runs the same playbooks against a build instance, and the result is the image. So the migration reuses the work we've done.

What has to be true first: state and config outside the instance (databases, object storage, parameters and secrets fetched at start), a replace path that's safe (health checks, gradual rollout), and an image pipeline that rebuilds at least weekly for patches. Without that, 'immutable' turns into old images nobody patches.

I'd migrate one stateless service first, measure time-to-scale, patch latency, drift incidents and change failure rate before and after, and expand only if the numbers improve.”

</details>

## How it works and why

**The two models.**

| | Push (Ansible against running hosts) | Immutable (bake, replace) |
| --- | --- | --- |
| Unit of change | A task run against live hosts | A new image version |
| Drift | Repaired on the next run, if the run covers it | Can't accumulate: hosts are replaced |
| Time for a new host to be ready | Boot + full playbook | Boot only |
| Small urgent change | Minutes | Rebuild + roll out the image |
| Production SSH needed | Yes, for the automation | Rarely; break-glass only |
| Works for stateful, long-lived hosts | Yes | Only with a careful replace story |
| Testing | Against hosts that may differ | Against the exact artifact that ships |

**Where Ansible fits in an image pipeline.** The Packer Ansible provisioner runs `ansible-playbook` against the build instance. It creates an inventory for it and connects over SSH (or a proxy). The same roles that configure live hosts today can configure the image. The pipeline then tests the image, for example with a scan and a boot test, versions it, and publishes it.

**Replacing instead of changing.** On AWS, an Auto Scaling group's instance refresh replaces instances with ones from a new launch template version in a controlled rollout. Other platforms have equivalents (managed instance groups, scale sets). This is the immutable equivalent of `serial` and `max_fail_percentage`: a gradual replacement with health checks.

**Patching changes shape.** In the push model, patching is a fleet run. In the immutable model, it's a rebuild on a schedule (weekly, plus urgent rebuilds), then a rollout. If the image pipeline is slow or manual, immutable fleets fall behind on patches. That's the main risk to manage.

The diagram shows the target split.

```mermaid
flowchart LR
  ROLES["Ansible roles<br/>(existing, in Git)"] -->|"build time"| PK["image pipeline:<br/>Packer + Ansible provisioner,<br/>scan, boot test"]
  PK -->|"versioned image"| REG["image registry /<br/>AMI catalogue"]
  REG -->|"instance refresh,<br/>health-checked"| STL["stateless tiers:<br/>web, API, workers"]
  ROLES -->|"run time, rings +<br/>max_fail_percentage 0"| MUT["stateful / special hosts:<br/>databases, bare metal"]
  STL -.->|"no SSH changes;<br/>replace to change"| STL
  MUT -->|"nightly check-mode<br/>drift report"| REP["drift report"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef imm fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef mut fill:#fef3c7,stroke:#d97706,color:#78350f
  class ROLES,PK,REG src
  class STL imm
  class MUT,REP mut
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, Debian containers; container start is far faster than a VM boot, so compare the *difference*, not the absolute numbers).

**Time for a new host to become ready:**

```text
push model:   container started, SSH ready after 1.0 s
              ansible-playbook bootstrap.yml (three imported playbooks): fresh1 : ok=14  changed=9  failed=0
              configured after 13.1 s
baked image:  same configuration committed into an image (docker commit, standing in for a Packer build)
              new container ready, already configured, after 0.9 s
              /etc/app.conf -> log_level=info ; /etc/support-contact -> on-call: platform-team
```

At scale-out time, the push model adds the whole playbook to every new instance's start-up. On real VMs with package installs, that's typically minutes, not seconds. The baked image moves that cost to build time, once per version.

**Drift: what each model does with a manual edit.** In the push model, someone changed `/etc/support-contact` by hand, and the next run repaired it:

```text
-on-call: someone-else
+on-call: platform-team
fresh1 : ok=3  changed=1  failed=0
```

Push repairs drift, but only for files the playbook manages, and only when it runs. In the immutable model, the edited host is simply replaced by the next rollout. Better still, nobody had SSH to edit it.

**Illustrative decision table for the 1,500 hosts** (fictional counts):

| Workload class | Hosts | State on instance | Change frequency | Decision |
| --- | --- | --- | --- | --- |
| Web and API tiers | 900 | None | Daily | **Immutable**, first wave |
| Queue workers | 250 | None | Weekly | **Immutable**, second wave |
| Databases (self-managed) | 120 | Yes | Monthly | **Push**, rings + drift report; revisit if moved to a managed service |
| Bastions, appliances | 30 | Some | Rare | **Push** |
| Legacy batch on bare metal | 200 | Yes | Weekly | **Push**, until replatformed |

**Migration plan** (illustrative):
1. Build the image pipeline from the existing roles. Weekly scheduled rebuilds and urgent rebuilds within 24 hours.
2. Move one web service. Measure scale-out time, patch latency, change failure rate and drift incidents for a month.
3. If better, move the remaining stateless tiers in waves. Remove production SSH for those groups except break-glass.
4. Keep Ansible push for the mutable estate, run in rings with failure thresholds and nightly check-mode drift reports.

## What changes if…

**Follow-up:** “A critical OpenSSL vulnerability is announced. How long does each part of the fleet take to be patched, and what would you change if the immutable side is slower?”

<details>
<summary>Answer</summary>

- **Push estate:** a patch playbook in rings: canary, early, broad. Hours, limited by how fast you're willing to roll, not by tooling.
- **Immutable estate:** rebuild the image (pipeline time), test it, then roll out with instance refresh. Each step can be fast, *if* the pipeline is automated and trusted. If image builds take a day or need manual steps, this side is slower.
- **If it's slower, fix the pipeline, not the model:**
  - an "urgent rebuild" path that runs the same tests;
  - pre-approved rollout settings for security rebuilds;
  - a target such as "patched image in production within 24 hours of a critical fix" that you measure.
- **Avoid the temptation to hot-patch the immutable hosts with Ansible.** It brings drift back, the next instance from the old image is unpatched, and the "immutable" fleet is no longer what the image says it is.

**Common mistake:** going immutable without a scheduled rebuild. Images are baked once and run for months, so the fleet is identical, but identically out of date.

</details>

## Practice and references

**Exercise:** Classify these four workloads as immutable or push, and name the one prerequisite you'd check first for each: (a) a stateless API in an autoscaling group; (b) a PostgreSQL primary on a VM; (c) a CI runner pool that installs tools per job; (d) an on-premises load balancer appliance with a vendor OS.

<details>
<summary>Answer key</summary>

- **(a) Immutable.** First prerequisite: config and secrets come from outside the image at start-up (parameter store, secrets manager), so one image serves every environment.
- **(b) Push**, at least for now. First check: a tested backup and failover procedure. Replacing a primary is a failover, not a routine change. Moving to a managed database service would remove the question.
- **(c) Immutable**, and ideally ephemeral: a fresh runner per job from a baked image. First check: build tools are pinned in the image, so jobs are reproducible and a compromised job can't persist.
- **(d) Push**, if anything. Vendor appliances often can't be imaged by you. First check: whether the vendor supports configuration through Ansible modules or an API, and how you back up and restore its config.

The pattern: the less state on the instance and the more often it changes, the stronger the case for immutable.

</details>

**References**

- Official: [Packer Ansible provisioner](https://developer.hashicorp.com/packer/integrations/hashicorp/ansible/latest/components/provisioner/ansible) — Reading goal: see how existing playbooks run at image build time.
- Official: [EC2 Auto Scaling instance refresh](https://docs.aws.amazon.com/autoscaling/ec2/userguide/asg-instance-refresh.html) — Reading goal: understand the replace-to-change rollout with health checks.
- Official: [Validating tasks: check mode and diff mode](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html) — Reading goal: use check mode for drift reports on the mutable estate.
- Study: [Ansible playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_intro.html) — Reading goal: revisit how playbooks both push changes and confirm the configuration of remote systems.

**Related:** [L-042 bad sshd config locks out the fleet](L-042-ansible-bad-sshd-config-locks-out-fleet.md) · [S-040 phased change across 2,000 hosts](../03-senior/S-040-ansible-phased-change-across-2000-hosts.md) · [S-042 playbook performance tuning](../03-senior/S-042-ansible-playbook-performance-tuning.md)
