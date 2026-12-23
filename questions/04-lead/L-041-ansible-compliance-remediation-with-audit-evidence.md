# L-041 · Design compliance remediation with Ansible that auditors will accept

> “An external audit found that our Linux hosts don't consistently meet our own hardening baseline, and the auditors want two things by next quarter: the gaps fixed, and evidence, per host and per control, that they stay fixed. Today we have a wiki page of controls and some ad-hoc scripts. Design the system: how controls are defined, how hosts are checked and fixed, and what evidence you hand the auditors.”

**ID:** L-041 · **Band:** Lead · **Technology:** Ansible · **Style:** Architecture · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Security, Architecture, Reliability · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Controls as code with IDs.** Each control is an idempotent task named with its control ID. It's mapped to the policy text, owned, versioned in Git and changed by review. The same code both checks and fixes.
- **Separate audit from remediation:**
  - **audit:** scheduled check-mode runs, which change nothing;
  - **remediation:** approved runs, rolled out in rings with failure thresholds;
  - **verify:** a check-mode run afterwards that proves the fix.
- **Evidence an auditor can trust.** A machine-readable record per run and per host and control, with the run type, time, playbook commit and runner identity. It's stored write-once and produced by the central runner, not someone's laptop.
- **Compliant file versus effective state.** A changed `sshd_config` isn't enforced until sshd reloads. Controls must test the effective state, or reload as part of the fix.
- **Exceptions and ownership:**
  - a documented exception process (control, host, owner, expiry);
  - a dashboard of compliance over time;
  - drift alerts between audits.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd build it in four layers.

**Controls as code.** Each control on the wiki becomes an idempotent Ansible task, named with its control ID, for example 'LNX-01 root login over SSH is disabled', in a compliance role in Git. A mapping file links each ID to the policy clause and an owner. Changes to controls go through pull requests, so the history of what we enforced, and when, is itself evidence.

**Audit runs.** Nightly, the central runner runs the role in check mode against every host. Check mode changes nothing, and a task that *would* change is a non-compliant control. A final task collects every host's results and writes a JSON record: run type, timestamp, playbook commit, and per host, per control: compliant or not. That goes to write-once storage, such as an S3 bucket with Object Lock, so nobody can edit history.

**Remediation runs.** Fixing is a separate, approved run, in rings: canary, then early, then broad, with `max_fail_percentage: 0`, because some controls (SSH, kernel parameters) can break hosts. Each remediation writes its own record. A check-mode verify run follows, and its record is the 'fixed' evidence.

**Exceptions and reporting.** Some hosts can't meet a control, like an appliance or a legacy system. They get a recorded exception: control ID, host, reason, owner and expiry date. The audit report shows them as 'excepted', not silently skipped. A dashboard shows compliance per control over time, and new drift between audits raises an alert to the owning team.

One trap: a control has to test what's *effective*, not just a file. Changing `sshd_config` isn't enforced until sshd reloads. So the fix includes a validated reload, and ideally the audit checks the running configuration too.”

</details>

## How it works and why

**Why check mode works as an audit.** In check mode, idempotent modules compare the current state with the desired state and report `changed` when they *would* act, without acting. If every control is an idempotent task, "would change" means "non-compliant". `ansible_check_mode` tells the play whether it's an audit or a remediation run, so the same code labels its own evidence.

**Evidence that holds up.** An auditor wants to know:
- **what was checked:** control IDs mapped to policy;
- **where:** every in-scope host, from the inventory source of truth, with unreachable hosts listed rather than missing;
- **when:** timestamped runs on a schedule;
- **with what logic:** the playbook commit;
- **by whom:** the central runner's identity, not personal credentials;
- **that it can't be altered afterwards:** S3 Object Lock, for example, stores objects in a write-once-read-many (WORM) model, and can help meet regulatory requirements.

**File versus effect.** sshd rereads its configuration only when it receives SIGHUP. A control that edits the file and stops there is compliant on disk and non-compliant in reality. Either reload (with `validate:` and the fresh-login guard from L-042), or check the effective setting, for example `sshd -T`, which prints the configuration sshd would load.

**Rollout safety.** Remediation is a fleet change like any other, so it uses rings, `serial` and `max_fail_percentage` (S-040). Some fixes change behaviour that applications rely on, so the canary ring and soak period matter as much as the code.

The diagram shows the loop.

```mermaid
flowchart LR
  POL["policy controls<br/>(LNX-01..)"] -->|"mapped, reviewed"| GIT["compliance role in Git<br/>(task per control ID)"]
  GIT --> RUN["central runner"]
  INV["inventory source of truth"] --> RUN
  RUN -->|"nightly --check"| AUD["audit record:<br/>host x control status"]
  AUD -->|"non-compliant"| APP["approved remediation<br/>rings, max_fail_percentage 0"]
  APP --> VER["verify --check"]
  VER --> EV["write-once evidence store<br/>(commit, time, runner)"]
  AUD --> EV
  EXC["exceptions register:<br/>owner + expiry"] --> REP["auditor report and<br/>compliance dashboard"]
  EV --> REP
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef run fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ev fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef exc fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  class POL,GIT,INV src
  class RUN,AUD,APP,VER run
  class EV,REP ev
  class EXC exc
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, eight Debian hosts web1–web8). Drift was introduced first:
- web2: `PermitRootLogin yes` appended;
- web5: `/etc/shadow` made mode 0644;
- web6: both.

**Controls as tasks, plus an evidence task:**

```yaml
  vars:
    run_kind: "{{ 'audit' if ansible_check_mode else 'remediate' }}"
  tasks:
    - name: "LNX-01 root login over SSH is disabled"
      ansible.builtin.lineinfile:
        path: /etc/ssh/sshd_config
        regexp: '^#?PermitRootLogin'
        line: PermitRootLogin no
        validate: /usr/sbin/sshd -t -f %s
      register: lnx01
    - name: "LNX-02 /etc/shadow is not world-readable"
      ansible.builtin.file: {path: /etc/shadow, mode: "0640"}
      register: lnx02
    - name: "LNX-03 login banner present"
      ansible.builtin.lineinfile: {path: /etc/motd, line: "Authorised use only. Activity may be monitored.", create: true}
      register: lnx03
    - name: Record per-host results
      ansible.builtin.set_fact:
        control_results:
          LNX-01: "{{ 'non-compliant' if lnx01 is changed else 'compliant' }}"
          LNX-02: "{{ 'non-compliant' if lnx02 is changed else 'compliant' }}"
          LNX-03: "{{ 'non-compliant' if lnx03 is changed else 'compliant' }}"
    - name: Write evidence file on the control node
      ansible.builtin.copy:
        dest: "/work/evidence/{{ run_kind }}-{{ evidence_id }}.json"
        content: "{{ {'run': run_kind, 'evidence_id': evidence_id, 'playbook_commit': commit,
                     'results': dict(ansible_play_hosts_all | zip(ansible_play_hosts_all | map('extract', hostvars, 'control_results')))} | to_nice_json }}"
      delegate_to: localhost
      become: false
      run_once: true
      check_mode: false
```

**Audit** (`--check`), non-compliant controls per host:

```text
web1 {'LNX-01': 'non-compliant', 'LNX-03': 'non-compliant'}
web2 {'LNX-01': 'non-compliant', 'LNX-03': 'non-compliant'}
web5 {'LNX-01': 'non-compliant', 'LNX-02': 'non-compliant', 'LNX-03': 'non-compliant'}
web6 {'LNX-01': 'non-compliant', 'LNX-02': 'non-compliant', 'LNX-03': 'non-compliant'}
… web3, web4, web7, web8 like web1
```

The audit found more than the drift we introduced. Every host failed LNX-01, because Debian's default config leaves `PermitRootLogin` commented out, and the built-in default isn't `no`. That's typical of a first audit: the baseline was never applied, not just eroded.

**Remediation in rings, then verification:**

```text
remediate, canary:   web1 : ok=5  changed=3
remediate, rest:     web2 : ok=5  changed=3    web3 : ok=4  changed=2 …
verify (--check):    web1 : ok=5  changed=1    web2 : ok=4  changed=0 …
evidence files:      audit-20261223T0900.json  remediate-20261223T1000-canary.json
                     remediate-20261223T1030.json  audit-20261223T1100.json
verify result:       24 of 24 controls compliant
afterwards:          web6 /etc/shadow mode 640; web2 line 125: PermitRootLogin no
```

web1's `changed=1` in the verify run is the evidence-file task itself (it runs for real with `check_mode: false`), not a control. Use a separate counter for controls, as the JSON does, rather than reading the recap.

**A gap this lab exposes.** The LNX-01 task changed the file but nothing reloaded sshd, so the running daemon kept its old setting. The production version notifies a validated reload with the fresh-login guard, or audits the effective config with `sshd -T`.

**Evidence record excerpt** (the verify run; two hosts shown, reformatted for space):

```json
{
    "evidence_id": "20261223T1100",
    "playbook_commit": "abc1234",
    "results": {
        "web1": {"LNX-01": "compliant", "LNX-02": "compliant", "LNX-03": "compliant"},
        "web2": {"LNX-01": "compliant", "LNX-02": "compliant", "LNX-03": "compliant"}
    },
    "run": "audit"
}
```

In production, add the run's start time, the runner identity, the inventory source, and lists of unreachable and excepted hosts.

## What changes if…

**Follow-up:** “The auditors ask how they know the evidence wasn't produced by a playbook that someone quietly weakened before the audit run. What's your answer?”

<details>
<summary>Answer</summary>

Show the chain from policy to record:
- **The control code is reviewed and versioned.** Every change to the compliance role is a pull request with approval, on a protected branch. Each evidence record names the commit it ran, so the auditor can read exactly what was checked.
- **Runs come from the central runner on a schedule,** with its own identity and logs. Personal machines can't write to the evidence store.
- **The evidence store is write-once** (Object Lock in compliance mode, for example), so records can't be edited or deleted within retention.
- **Independent sampling.** Offer the auditors a sample of hosts to check by hand, or with a second tool, and compare with the records.
- **Control changes are themselves reported:** a list of control-code changes in the period, with reviewers.

**Common mistake:** treating "the playbook ran green" as compliance evidence. A recap shows tasks executed, not which controls passed on which hosts, and it isn't retained or tamper-evident. Auditors need per-control, per-host records tied to the code version.

</details>

## Practice and references

**Exercise:** Add a control "LNX-04 IP forwarding is disabled" (`net.ipv4.ip_forward = 0`) to the role. Which module would you use, how does check mode report a non-compliant host, and how would you record a documented exception for the two router hosts that need forwarding?

<details>
<summary>Answer key</summary>

- **Module:** `ansible.posix.sysctl` with `name: net.ipv4.ip_forward`, `value: '0'`, `sysctl_set: true` and `state: present`. It sets both the persistent file and the running value. The running value is the effective state, which is what matters.
- **In check mode**, a host with forwarding on reports `changed` for that task. Register it and map it to `LNX-04: non-compliant`, as with the other controls.
- **Exception:**
  - keep an exceptions file in Git (`control: LNX-04, hosts: [router1, router2], reason, owner, expires: 2027-06-30`);
  - skip the task for those hosts with `when: inventory_hostname not in lnx04_exceptions`;
  - record them as `excepted` (not `compliant`) in the evidence;
  - after the expiry date, the exception stops applying and the hosts show as non-compliant until it's renewed.
- Test on a disposable host. Changing `ip_forward` on a real router breaks routing.

</details>

**References**

- Official: [Validating tasks: check mode and diff mode](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html) — Reading goal: understand why check mode can serve as a non-changing audit.
- Official: [Special variables](https://docs.ansible.com/projects/ansible/latest/reference_appendices/special_variables.html) — Reading goal: use `ansible_check_mode` and `ansible_play_hosts_all` in evidence tasks.
- Official: [Amazon S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html) — Reading goal: store evidence in a write-once-read-many model.
- Official: [sshd(8) manual page](https://man7.org/linux/man-pages/man8/sshd.8.html) — Reading goal: see when sshd rereads its configuration, and the `-T` and `-t` options.
- Study: [Controlling where tasks run: delegation](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_delegation.html) — Reading goal: write evidence once per run with `delegate_to` and `run_once`.

**Related:** [L-042 bad sshd config locks out the fleet](L-042-ansible-bad-sshd-config-locks-out-fleet.md) · [S-040 phased change across 2,000 hosts](../03-senior/S-040-ansible-phased-change-across-2000-hosts.md) · [L-005 finance data freshness SLO](L-005-finance-data-freshness-slo.md)
