# L-017 · The fleet's OS is past end of support: choose the way out

> “We still run about 2,400 EC2 instances on Amazon Linux 2, which reached end of support on 30 June 2026. Some are three-year-old pets, some come from launch templates, some run software only tested on AL2. Security wants a plan this month. What do you choose, in what order, and how do you avoid doing this again in three years?”

**ID:** L-017 · **Band:** Lead · **Technology:** Linux · **Style:** Decision · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Security, Reliability · **Also:** AWS · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- You state the risk plainly: after end of support there are no standard security updates, so exposure grows with every new vulnerability.
- You build an **inventory with risk ranking** before choosing:
  - by exposure (internet-facing first);
  - by data sensitivity;
  - by how the instances are built (image and template versus hand-made).
- You compare realistic targets, each with its own trade-offs:
  - **Amazon Linux 2023** (AL2023), supported until June 2029;
  - another distribution;
  - moving workloads to containers or managed services, which removes OS ownership.
- You know AL2023 is a **new OS, not a patch**, and plan for what breaks:
  - newer glibc and OpenSSL;
  - no Python 2;
  - `dnf` instead of `yum`;
  - no EPEL;
  - cgroup v2;
  - systemd timers and the journal instead of cron and rsyslog.
- You use **compensating controls** for whatever can't move quickly, and fix the process so the next major version is routine:
  - golden images;
  - immutable replacement;
  - a support calendar.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First the risk: AL2 is no longer getting standard security updates, so every new vulnerability stays open. That's a growing risk, not a fixed one, so speed matters most for exposed systems.

Week one is inventory. Systems Manager Inventory reports platform name and version per instance. I'd join that with tags for owner, environment and internet exposure, and with how each instance is built: launch template and image, or hand-built. That gives four buckets:
- internet-facing;
- sensitive data;
- easy rebuilds from templates;
- hard pets.

Target: AL2023 for most of the fleet. It's the supported Amazon Linux, standard support until June 2027 and maintenance until June 2029, and it stays closest to what teams know. Containerising or moving to managed services is better long-term where it's already planned, but I wouldn't block an urgent security migration on a re-platforming project.

AL2023 is a different OS, so testing matters. In a quick comparison of the container images:
- glibc goes from 2.26 to 2.34;
- OpenSSL from 1.0.2 to 3.5;
- Python 2 is gone;
- `yum` becomes `dnf`.

AWS's comparison also lists no EPEL, cgroup v2, and systemd timers and the journal replacing cron and rsyslog. Apps with old TLS settings or Python 2 scripts will break.

Order: internet-facing and sensitive first, through image pipelines and rolling replacement. Templated services go in waves next. The pets get rebuilt as code, or isolated. For anything that can't move in time, compensating controls:
- no inbound internet;
- tight security groups;
- extra monitoring;
- a signed risk acceptance with an end date.

To avoid a repeat: one golden image pipeline per OS ([L-019](L-019-golden-image-pipeline-and-cis-hardening.md)), instances replaced from images on a schedule, and an OS support calendar reviewed quarterly, so the next move starts two years early, not six months late.”

</details>

## How it works and why

**Dates that drive the plan.**

| Release | Status on 2026-12-22 |
| --- | --- |
| Amazon Linux 2 | Reached end of support on 2026-06-30; no standard security updates. AWS advises migrating to AL2023 now rather than waiting for a later version |
| Amazon Linux 2023 | Released March 2023. Standard support (quarterly minor updates) until 2027-06-30; maintenance (security updates and critical fixes) until 2029-06-30 |

**What changes from AL2 to AL2023.** From AWS's comparison page:
- packages and features removed: EPEL, Python 2.7, 32-bit x86 packages, `lsb_release`;
- deterministic upgrades through versioned repositories;
- gp3 as the default volume type;
- cgroup v2;
- systemd timers instead of cron, and the systemd journal instead of rsyslog;
- a newer toolchain;
- Amazon Corretto as the default JVM;
- AWS CLI v2.

**Deterministic upgrades** lock an instance to a repository version. You move on deliberately with `dnf upgrade --releasever=VERSION`, which fits image pipelines and makes fleets consistent.

**Choosing a target.**

| Option | Good when | Cost and risk |
| --- | --- | --- |
| AL2023 | Most EC2 workloads; teams know Amazon Linux | Real compatibility testing; next major move before mid-2029 |
| Another distribution (for example an Ubuntu LTS or RHEL) | Vendor certification needs it, or the org standardises on it | New tooling and skills; licensing for some |
| Containers on ECS/EKS or managed services | Workload is stateless or already being re-platformed | Bigger change per service; best long-term reduction in OS ownership |
| Stay, with compensating controls | A few systems that truly can't move yet | Risk grows; needs explicit, time-limited acceptance |

**Inventory.** Systems Manager Inventory collects instance metadata including `PlatformName` and `PlatformVersion`, which you can query across accounts. Instances without the SSM agent need another source, such as the AMI ID from EC2 and the image's name or description.

**Compensating controls.** If a system must stay on AL2 for a while:
- remove direct internet exposure (put it behind a load balancer or proxy, or make it private-only);
- restrict security groups to known callers;
- add host-based detection;
- set an explicit end date, owned by a named person, in the risk register.

The diagram shows the programme. Blue is discovery, red is the urgent path, green is the steady state.

```mermaid
flowchart LR
  I["Inventory:<br/>SSM PlatformName/Version<br/>+ tags + build method"] -->|"rank by exposure<br/>and data"| R{"Bucket"}
  R -->|"internet-facing<br/>or sensitive"| U["Wave 1: AL2023 images,<br/>rolling replacement"]
  R -->|"templated services"| W["Waves 2-3: per team"]
  R -->|"pets / can't move"| P["Rebuild as code,<br/>or isolate + risk acceptance"]
  U -->|"done"| S["Steady state: golden images,<br/>scheduled replacement,<br/>support calendar"]
  W --> S
  P --> S
  classDef disc fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef urgent fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef steady fill:#dcfce7,stroke:#15803d,color:#14532d
  class I,R disc
  class U,P urgent
  class W,S steady
```

## Worked example

**What changes inside the OS.** Real output from the official container images (`amazonlinux:2` and `amazonlinux:2023`; container images are minimal, so check the full AMI too):

```text
== amazonlinux:2
Amazon Linux 2
python2: present
python3: not installed
glibc-2.26-64.amzn2.0.9
openssl-libs-1.0.2k-24.amzn2.0.24
pkg: yum

== amazonlinux:2023
Amazon Linux 2023.12.20261217
python2: absent
Python 3.9.25
glibc-2.34-231.amzn2023.0.8
openssl-libs-3.5.8-1.amzn2023.0.5
pkg: dnf
```

Things to test per application:
- Python 2 scripts, including in user data and cron jobs;
- binaries linked against old OpenSSL 1.0;
- TLS settings that OpenSSL 3 rejects by default;
- scripts that call `yum` or `amazon-linux-extras`;
- packages pulled from EPEL;
- tools that read `/var/log/messages`, which AL2023 doesn't write because it uses the journal.

**An inventory query** (Systems Manager Inventory through the AWS CLI; one account and Region; output illustrative):

```text
$ aws ssm get-inventory \
    --filters Key=AWS:InstanceInformation.PlatformName,Values="Amazon Linux",Type=Equal \
    --query 'Entities[].Data."AWS:InstanceInformation".Content[0].[InstanceId,PlatformVersion]' \
    --output text | sort -k2 | uniq -c -f1
   2391 i-0abc123example   2
    406 i-0def456example   2023
```

**Wave plan (illustrative):**

| Wave | Scope | Instances | Target date |
| --- | --- | --- | --- |
| 1 | Internet-facing and PCI services | 310 | 4 weeks |
| 2 | Templated internal services | 1,650 | 10 weeks |
| 3 | Batch and tooling | 280 | 14 weeks |
| Exceptions | Pets and vendor-locked | 151 | Isolated now; rebuilt or retired by 20 weeks |

## What changes if…

**Follow-up:** “A vendor's appliance software is certified only on AL2 and the vendor's AL2023 version is a year away. It handles payments. What do you do?”

<details>
<summary>Answer</summary>

Contain the system and the risk, and push the vendor:
- isolate it in its own subnet with no internet access;
- allow only the exact callers it needs through security groups;
- put it behind a proxy or load balancer;
- add host-based detection and alerting;
- review the vendor's own security advisories regularly.

Record a risk acceptance signed by the business owner with a fixed review date. In parallel, ask the vendor for a firm date, an interim support statement, or an alternative deployment (for example a container image on a supported host). Start evaluating replacement vendors if their date slips. A payments system on an unsupported OS also affects compliance, so involve your compliance owner early.

**Common mistake:** treating the exception as permanent. Without an owner and an end date, the one exception becomes twenty, and you're back here in three years.

</details>

## Practice and references

**Exercise:** Run the `amazonlinux:2` and `amazonlinux:2023` container images and compare glibc, OpenSSL, Python and package manager versions. Then list three things in one of your own applications or scripts that would break.

<details>
<summary>Answer key</summary>

You'll see glibc 2.26 against 2.34, OpenSSL 1.0.2 against 3.x, Python 2 present against absent (Python 3.9 on AL2023), and `yum` against `dnf`; exact package builds change with each image update. Typical breakages:
- `#!/usr/bin/env python` or Python 2 syntax in scripts;
- binaries or libraries linked against `libssl.so.10`;
- legacy TLS ciphers or short keys that OpenSSL 3 refuses;
- `amazon-linux-extras` or EPEL in bootstrap scripts;
- log shippers reading `/var/log/messages`.

Pulling and running the images locally costs nothing; remove them afterwards.

</details>

**References**

- Official: [Amazon Linux 2 FAQs](https://aws.amazon.com/amazon-linux-2/faqs/) — Reading goal: confirm the end-of-support date and AWS's migration advice.
- Official: [AL2023 release cadence](https://docs.aws.amazon.com/linux/al2023/ug/release-cadence.html) — Reading goal: plan around standard support and maintenance end dates.
- Official: [Comparing AL2 and AL2023](https://docs.aws.amazon.com/linux/al2023/ug/compare-with-al2.html) — Reading goal: list removed packages and changed defaults.
- Official: [Deterministic upgrades on AL2023](https://docs.aws.amazon.com/linux/al2023/ug/deterministic-upgrades.html) — Reading goal: control repository versions across a fleet.
- Official: [Systems Manager Inventory metadata](https://docs.aws.amazon.com/systems-manager/latest/userguide/inventory-schema.html) — Reading goal: query platform name and version per instance.
- Study: [AWS Well-Architected Security pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/security.html) — Reading goal: frame OS currency as part of infrastructure protection.

**Related:** [L-019 golden image pipeline and CIS hardening](L-019-golden-image-pipeline-and-cis-hardening.md) · [L-018 latency regression after a kernel upgrade](L-018-latency-regression-after-kernel-upgrade.md) · [L-002 single account to multi-account](L-002-single-account-to-multi-account.md)
