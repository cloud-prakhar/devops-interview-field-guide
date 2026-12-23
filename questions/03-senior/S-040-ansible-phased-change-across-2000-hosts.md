# S-040 · Design a phased Ansible rollout to 2,000 hosts

> “Security wants a new SSH and kernel-parameter hardening baseline on all 2,000 Linux hosts: web, API, batch and database servers across three regions. It must be done within two weeks, without an outage, and with evidence of which hosts have it. Design the rollout with Ansible: how hosts are grouped, how the change moves through the fleet, what stops it, and how you'd undo it.”

**ID:** S-040 · **Band:** Senior · **Technology:** Ansible · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Architecture, Reliability, Security · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Inventory from a source of truth, not a hand-kept file.** Use a cloud or CMDB inventory plugin, with groups for role, region and environment. Rings are assigned automatically and deterministically.
- **Rings with gates:**
  - a canary per role and region;
  - an early ring of about 5%;
  - then the broad fleet in batches;
  - a soak period between rings, and a human or automated go/no-go.
- **Stop conditions that actually stop.** `max_fail_percentage: 0` (or a small explicit value) on every ring's play. Without it, a failing early ring doesn't stop the broad ring. Use pre-flight `assert`s and post-change health checks that fail the task.
- **Safety per host:**
  - drain from load balancers;
  - `block`/`rescue` to restore the previous files;
  - `validate:` for the SSH daemon config;
  - databases and singletons handled separately, one at a time.
- **Evidence and rollback:** run from a central runner with logs kept. A verification play reports compliance per host, and a tested rollback play restores the previous baseline.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd design it in four parts: targeting, the change itself, the rollout gates, and evidence.

**Targeting.** The inventory comes from the cloud APIs or the CMDB through inventory plugins, so it's complete and current. Groups for role, region and environment come from tags. Rings are assigned automatically with the `constructed` inventory plugin:
- a named canary host per role and region;
- an early ring of about 5%, chosen by a hash of the hostname, so it's deterministic and spread across roles;
- everything else.

**The change.** One role with the hardening tasks, written to be idempotent. Pre-flight asserts check the OS version, free disk space and that we can still `sudo`. The SSH config is rendered with `validate: sshd -t -f %s`, so an invalid file is never put in place. Each host's change sits in a `block` whose `rescue` restores the backed-up files and then fails the host explicitly. Web and API hosts are drained from the load balancer first. Databases go one at a time, in their own play, with the DBA on hand.

**The rollout.** One play per ring, each with `max_fail_percentage: 0`. That matters: without a threshold, a failure in the early ring doesn't stop the broad ring. I tested that. The broad ring also uses `serial`, so it moves in batches. Between rings there's a soak period, a day for canaries and two days for early, watching error rates and SSH access alerts, then a go/no-go. In practice each ring is a separate pipeline stage with an approval.

**Evidence and rollback.** Everything runs from a central runner (CI or an automation controller), never laptops, so logs and recaps are kept. A read-only verification play, run with `--check`, reports per host whether the baseline is in place. That's the evidence for security. And a rollback play, tested on the canaries before we start, restores the previous baseline.”

</details>

## How it works and why

**Request path: how a host gets the change.**
1. The pipeline stage for a ring starts the playbook on the central runner.
2. The inventory plugins query the source of truth. The `constructed` plugin computes each host's ring from its hostname and tags (`compose`) and creates groups (`keyed_groups`), such as `ring_canary`, `ring_early` and `ring_broad`.
3. The ring's play targets `ring_x:&linux`. `serial` sets batch sizes and `max_fail_percentage` the stop rule.
4. Per host:
   - pre-flight `assert`s;
   - drain from the load balancer (`delegate_to`);
   - a `block` with backup, change, `validate`d config and service reload;
   - a health check;
   - undrain.

**Failure path.**
- **A pre-flight assert fails:** the host is skipped with a clear reason, and nothing changes on it.
- **A change or health check fails:** `rescue` restores the backup and calls `fail`. Without that explicit `fail`, a successful rescue would count as success and not trigger the threshold (see S-041).
- **The threshold is exceeded:** the playbook stops (`NO MORE HOSTS LEFT`). Later rings in the same playbook don't run, and the pipeline stage fails.
- **Unreachable hosts:** they're reported, and they were untouched. A later "catch-up" run picks them up.

**Recovery path.** The rollback play is the same structure with the previous baseline. It's idempotent, so it's safe to run on hosts in any state. It's tested on the canaries before the rollout starts.

**Why rings plus soak time.** Many hardening problems appear later, not during the run. For example, a batch job that uses an SSH option you disabled fails at 02:00, or an application breaks under a kernel parameter only at peak load. The soak period is what turns the canaries into real evidence.

```mermaid
flowchart LR
  SOT["cloud APIs / CMDB<br/>(inventory plugins)"] -->|"hosts + tags"| CON["constructed plugin:<br/>ring = canary / early / broad"]
  CON --> RUN["central runner<br/>(pipeline stage per ring)"]
  RUN -->|"play: ring_canary<br/>max_fail_percentage 0"| C["canary hosts<br/>per role + region"]
  C -->|"soak 1 day, go/no-go"| E["early ring ~5%"]
  E -->|"soak 2 days, go/no-go"| B["broad ring<br/>serial batches"]
  B --> V["verify play (--check):<br/>compliance per host"]
  C -.->|"failure: rescue restores files,<br/>playbook stops"| RB["rollback play<br/>(tested first)"]
  E -.-> RB
  B -.-> RB
  V -->|"report"| SEC["evidence for security"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef ring fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ev fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  class SOT,CON,RUN src
  class C,E,B ring
  class RB bad
  class V,SEC ev
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, web1–web8 and db1–db2 in a static inventory standing in for a cloud inventory plugin).

**1. Rings from a `constructed` inventory source**, in an inventory directory next to the hosts file:

```yaml
# inventory/20-rings.yml
plugin: ansible.builtin.constructed
strict: true
compose:
  ring: "'canary' if inventory_hostname in ['web1'] else ('early' if (inventory_hostname | hash('md5'))[0] in '01234567' else 'broad')"
keyed_groups:
  - key: ring
    prefix: ring
```

```text
$ ansible-inventory -i inventory --graph
  |--@ring_canary:   web1
  |--@ring_broad:    web2 web3 web6 web8 db1 db2
  |--@ring_early:    web4 web5 web7
```

The hash makes ring membership stable across runs, so a host doesn't move between rings. In production you'd choose the hash range to give about 5% early, and name the canaries explicitly per role and region.

**2. One play per ring, failure in the early ring** (`web4`'s health check made to fail):

```yaml
- name: Ring canary
  hosts: "ring_canary:&web"
  max_fail_percentage: 0
  tasks: &change
    - name: Apply hardening level 2
      ansible.builtin.copy: {dest: /etc/hardening-level, content: "2\n"}
    - name: Post-change health check
      ansible.builtin.command: /bin/true
      failed_when: inventory_hostname in (bad_hosts | default('')).split(',')
      changed_when: false
- name: Ring early
  hosts: "ring_early:&web"
  max_fail_percentage: 0
  tasks: *change
- name: Ring broad
  hosts: "ring_broad:&web"
  serial: "50%"
  max_fail_percentage: 0
  tasks: *change
```

| Version | Output | Hardening level afterwards | Exit code |
| --- | --- | --- | --- |
| With `max_fail_percentage: 0` | `fatal: [web4]`, then `NO MORE HOSTS LEFT` | canary + early = 2; **broad (web2, web3, web6, web8) = 1** | 2 |
| Threshold lines removed | `fatal: [web4]`, broad ring runs anyway | **all eight hosts = 2** | 2 |

Both runs exit with code 2, so a pipeline that only checks "failed or not" sees the same thing. The difference is that, without the threshold, the broad ring had already been changed by the time anyone looked.

**3. Per-host pieces for the real baseline** (illustrative; paths and the reload command depend on the distribution):

```yaml
- name: Pre-flight
  ansible.builtin.assert:
    that:
      - ansible_facts.distribution_major_version is version('9', '>=')
      - (ansible_facts.mounts | selectattr('mount', 'equalto', '/') | first).size_available > 1073741824
    fail_msg: "pre-flight failed: OS too old or less than 1 GiB free on /"
- name: Hardening, with per-host rollback
  block:
    - name: Back up sshd_config
      ansible.builtin.copy: {src: /etc/ssh/sshd_config, dest: /etc/ssh/sshd_config.pre-baseline, remote_src: true}
    - name: Render hardened sshd_config
      ansible.builtin.template:
        src: sshd_config.j2
        dest: /etc/ssh/sshd_config
        validate: /usr/sbin/sshd -t -f %s
      notify: Reload sshd
    - name: Apply reload now
      ansible.builtin.meta: flush_handlers
    - name: A NEW SSH login works (no reuse of the open connection)
      ansible.builtin.command: >-
        ssh -o ControlPath=none -o BatchMode=yes -o ConnectTimeout=5
        {{ ansible_user | default('ops') }}@{{ inventory_hostname }} true
      delegate_to: localhost
      become: false
      changed_when: false
      retries: 3
      delay: 2
      register: fresh
      until: fresh.rc == 0
  rescue:
    - name: Restore previous sshd_config
      ansible.builtin.copy: {src: /etc/ssh/sshd_config.pre-baseline, dest: /etc/ssh/sshd_config, remote_src: true}
    - name: Reload sshd with the old config
      ansible.builtin.service: {name: sshd, state: reloaded}
    - name: Fail the host explicitly
      ansible.builtin.fail: {msg: "baseline failed and was rolled back on {{ inventory_hostname }}"}
```

Two details matter here. `validate:` catches syntax errors, but not a valid config that locks users out, such as an `AllowUsers` line that leaves out the automation account. And the login test must open a *new* connection: Ansible reuses its open SSH connection (`ControlPersist`), so a check over that connection would pass even when new logins fail. L-042 shows both as an incident, tested in the lab.

## What changes if…

**Follow-up:** “Halfway through the broad ring, a team reports their nightly batch jobs failing on hardened hosts. The playbook itself is green. What do you do?”

<details>
<summary>Answer</summary>

Treat it as a rollout failure, even though the playbook passed:
- **Stop the rollout.** Pause the remaining pipeline stages. Nothing new gets the baseline until it's understood.
- **Scope it with evidence.** Do the failures line up with hardened hosts and timing? The verification play's report tells you which hosts have the baseline. Compare with the failing jobs' hosts.
- **Mitigate narrowly.** Run the rollback play with `--limit` on the batch hosts only, if the jobs are business-critical. Leave the rest of the fleet hardened.
- **Fix the gap in the design.** The health check didn't cover batch workloads, and the soak period didn't include a nightly run for that role. Add a canary per role that runs its real workloads during the soak, and a check for the specific setting (for example an SSH option or kernel parameter the jobs need), or an agreed exception in the baseline.

**Common mistake:** treating a green recap as proof of success. The recap proves the tasks ran. The soak period and per-role canaries prove the change is safe.

</details>

## Practice and references

**Exercise:** Write the `constructed` inventory configuration that puts one named canary per role (`web1`, `api1`, `batch1`) into `ring_canary`, and about 1 in 16 of the remaining hosts into `ring_early` using a hash. Then write the `hosts:` pattern for a play that targets early-ring hosts that are also in the `region_eu` group.

<details>
<summary>Answer key</summary>

```yaml
plugin: ansible.builtin.constructed
strict: true
compose:
  ring: >-
    'canary' if inventory_hostname in ['web1', 'api1', 'batch1']
    else ('early' if (inventory_hostname | hash('md5'))[0] == '0' else 'broad')
keyed_groups:
  - key: ring
    prefix: ring
```

- The first hex character of an MD5 hash is one of 16 values, so `== '0'` selects roughly 1 in 16 (about 6%). It's deterministic for a given hostname.
- Pattern: `hosts: "ring_early:&region_eu"`, the intersection of the two groups.
- Check with `ansible-inventory -i inventory --graph` and `ansible-playbook play.yml --list-hosts` before running anything. Both are read-only.

</details>

**References**

- Official: [ansible.builtin.constructed inventory](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/constructed_inventory.html) — Reading goal: build groups and variables with `compose`, `groups` and `keyed_groups`.
- Official: [amazon.aws.aws_ec2 inventory](https://docs.ansible.com/projects/ansible/latest/collections/amazon/aws/aws_ec2_inventory.html) — Reading goal: see how a cloud inventory plugin builds groups from tags.
- Official: [Error handling in playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_error_handling.html) — Reading goal: set `max_fail_percentage` and understand when a play stops.
- Official: [ansible.builtin.assert module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/assert_module.html) — Reading goal: write pre-flight checks with clear failure messages.
- Study: [Controlling where tasks run: delegation](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_delegation.html) — Reading goal: run checks from the control node or a load balancer with `delegate_to`.

**Related:** [S-041 partial failure midway](S-041-ansible-partial-failure-midway.md) · [P-041 rolling update with serial and max_fail_percentage](../02-practitioner/P-041-ansible-rolling-update-serial-max-fail-percentage.md) · [S-042 playbook performance tuning](S-042-ansible-playbook-performance-tuning.md)
