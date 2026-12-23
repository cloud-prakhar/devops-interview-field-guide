# L-042 · An Ansible change to sshd locked us out of the fleet: lead the recovery

> “At 16:10 a hardening playbook pushed a new `sshd_config` to every Linux host at once. The recap was green. By 16:20 nobody could SSH to anything: not engineers, not Ansible, not the deploy pipeline. A handful of hosts refuse connections entirely; the rest say ‘Permission denied’. Production traffic is still flowing. You're the incident lead. What do you do, and what changes afterwards?”

**ID:** L-042 · **Band:** Lead · **Technology:** Ansible · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Reliability, Security · **Also:** AWS · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Assess impact before acting.** Traffic still flows, so this is a loss of *management access*, not an outage. That buys time to recover carefully. But deploys, patching and incident response are blocked, so it's still severe.
- **Two different failures behind two symptoms:**
  - **"Connection refused":** a config sshd can't parse. On reload, sshd exits.
  - **"Permission denied":** a *valid* config that excludes the users, for example an `AllowUsers` line without the automation account.
  `sshd -t` (and Ansible's `validate:`) catches only the first.
- **Out-of-band access is the recovery path.** Cloud agents (AWS Systems Manager Session Manager and Run Command), serial consoles, or still-open sessions. Restore the previous file at scale through that path, canary first.
- **Don't make it worse.** No more pushes through Ansible, which can't connect anyway. Don't reboot hosts hoping it helps, because a bad config persists across reboots. Coordinate one recovery action.
- **The postmortem fixes the system:**
  - `validate:` for syntax;
  - a fresh-login check after the reload, with a rollback over the still-open connection;
  - `serial` with a canary and `max_fail_percentage: 0`;
  - a break-glass access path that doesn't depend on sshd.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, scope it. Production is serving, so customers aren't affected yet. What we've lost is the ability to manage hosts: no deploys, no patches, no SSH during another incident. I'd declare an incident, freeze deploys and changes, and ask everyone to stop trying fixes on their own.

Next, I'd look for any session that still works. Existing SSH sessions usually survive an sshd reload. In our lab, Ansible's persistent connection kept working after the reload, while new logins were denied. Anyone with an open session keeps it, and is told not to close it.

Then I'd read the two symptoms:
- **'Connection refused'** means sshd isn't listening. A config it can't parse makes sshd exit on reload.
- **'Permission denied'** means sshd is running but rejects us. That's a valid config that excludes our users, like an `AllowUsers` line missing the automation account or the admin group.

The diff of the playbook change tells us which lines are responsible.

Recovery goes through the out-of-band path. On AWS that's Systems Manager: Session Manager for one host, and Run Command to restore the backed-up `sshd_config` and reload sshd across many. It doesn't need SSH or inbound ports. I'd do one canary host first, prove a new SSH login works, then the rest in batches. Hosts without the agent need the serial console, one by one. That's the slow tail, so I'd start it in parallel.

Afterwards, a blameless postmortem. The playbook had no `serial`, no canary, no check that a *new* login still works, and no rollback. `sshd -t` alone wouldn't have saved us from the 'Permission denied' half. Actions:
- validate the syntax;
- after the reload, test a fresh login from the control node, and if it fails, restore the old file over the connection that's still open;
- roll out in rings with a zero failure threshold;
- give every host a break-glass access path that doesn't depend on sshd, checked regularly.”

</details>

## How it works and why

**Why the recap was green.** Ansible's tasks succeeded: the file was written and the reload signal was sent. Ansible had no task that tested whether a *new* login still worked. And within a run, Ansible reuses its SSH connection (`ControlPersist`, 60 seconds by default), so later tasks kept working over the old connection.

**Two failure mechanisms.**
- **Unparseable config.** sshd rereads its configuration on SIGHUP by executing itself again. If the new file has a bad option, the new process refuses to start and the daemon exits. New connections are refused. `sshd -t` (test mode) checks the configuration file's validity and the keys, so `validate: /usr/sbin/sshd -t -f %s` on the Ansible task stops the bad file from ever being put in place.
- **Valid but exclusive config.** `AllowUsers`, `AllowGroups`, `AuthenticationMethods` or a `Match` block can be perfectly valid and still exclude every account you use. `sshd_config(5)` says that if `AllowUsers` is specified, login is allowed only for user names matching its patterns. `sshd -t` can't know who *should* be able to log in, so only a real login test catches this.

**Recovery paths that don't use sshd.**
- **AWS Systems Manager Session Manager** gives a shell without inbound ports, bastion hosts or SSH keys.
- **Run Command** performs one-time configuration changes at scale.
- **The EC2 serial console** reaches the instance's serial port without any networking. It's the last resort for hosts without a working agent.

Other clouds have equivalents. Whatever the platform, the point is the same: management access needs a second path that doesn't depend on the thing you're changing.

The diagram shows the incident and recovery paths.

```mermaid
flowchart TD
  PB["playbook: new sshd_config<br/>to all hosts at once"] --> RL["SIGHUP: sshd re-executes"]
  RL -->|"bad option"| X1["sshd exits:<br/>Connection refused"]
  RL -->|"valid, but AllowUsers<br/>excludes our accounts"| X2["sshd running:<br/>Permission denied"]
  X1 --> OOB["out-of-band path:<br/>Session Manager / Run Command,<br/>serial console"]
  X2 --> OOB
  OPEN["still-open SSH sessions"] -.->|"use, don't close"| FIX
  OOB -->|"canary host first"| FIX["restore sshd_config.pre-change,<br/>reload, test NEW login"]
  FIX -->|"batches"| DONE["fleet manageable again"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef path fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef step fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  class PB,RL step
  class X1,X2 bad
  class OOB,OPEN path
  class FIX,DONE good
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, Debian containers running `sshd -D` as their main process; a "reload" is `kill -HUP` to the daemon).

**1. A typo, without `validate:`** (`PermitRootLogn no` appended on web7):

```text
changed: [web7]                                     <- file written
fatal: [web7]: UNREACHABLE! … ssh: connect to host web7 port 22: Connection refused
sshd log:  Received SIGHUP; restarting.
           /etc/ssh/sshd_config: line 125: Bad configuration option: PermitRootLogn
           /etc/ssh/sshd_config: terminating, 1 bad configuration options
```

The daemon exited. In the lab, recovery meant copying the original file back without SSH (the equivalent of a serial console or agent), then starting sshd.

**2. The same typo, with `validate: /usr/sbin/sshd -t -f %s`** (web8):

```text
fatal: [web8]: FAILED! => "msg": "failed to validate: rc:255 error: …: line 125: Bad configuration option: PermitRootLogn"
```

The live file was never touched.

**3. A valid config that locks everyone out** (`AllowUsers admin` appended; the automation account is `ops`). `validate:` passes:

```text
PLAY RECAP: web8 : ok=2  changed=2  unreachable=0  failed=0        <- green
then, a new login:  ops@web8: Permission denied (publickey,password).
ansible web8 -m ping  ->  UNREACHABLE … Permission denied
```

**4. The guard that catches it.** In a `block`: back up, change (validated), reload, then test a *new* login from the control node with connection reuse disabled. On failure, `rescue` restores the old file over the connection that's still open:

```yaml
- name: Fresh SSH login from the control node (no connection reuse)
  ansible.builtin.command: >-
    ssh -o ControlPath=none -o BatchMode=yes -o ConnectTimeout=5
    -i /work/id_lab ops@{{ inventory_hostname }} true
  delegate_to: localhost
  become: false
  retries: 3
  delay: 2
  register: fresh
  until: fresh.rc == 0
  changed_when: false
```

The run targeted web8, web6 and web5, with `serial: 1` and `max_fail_percentage: 0`:

```text
TASK [Reload sshd]                                      changed: [web8]
TASK [Fresh SSH login from the control node]            FAILED - RETRYING … (2 retries left) … (0 retries left)
                                                        fatal: [web8 -> localhost]: FAILED!
TASK [Restore previous sshd_config over the still-open connection]   changed: [web8]
TASK [Reload sshd with the old config]                  changed: [web8]
TASK [Stop the rollout]   fatal: [web8]: FAILED! => web8: new logins failed after the change; restored previous sshd_config
NO MORE HOSTS LEFT
web8 : ok=5  changed=5  failed=1  rescued=1
afterwards: new login to web8 works; web6 and web5 untouched
```

Two details made this work. Ansible's persistent connection survived the sshd reload, so the rescue could still reach the host. And `-o ControlPath=none` forced the test to open a *new* connection, so it saw what any new user would see.

**Illustrative incident timeline** (fictional):

| Time | Event |
| --- | --- |
| 16:10 | Hardening playbook runs on all 1,800 hosts at once; recap green |
| 16:18 | Deploy pipeline fails: `Permission denied`; on-call can't SSH |
| 16:25 | Incident declared; changes frozen; open sessions identified (3 engineers) |
| 16:40 | Diff shows `AllowUsers` without the automation account; 40 hosts also had a typo (`Connection refused`) |
| 16:55 | Run Command restores the backup on 1 canary; new SSH login confirmed |
| 17:30 | Restored in batches on 1,744 agent-managed hosts |
| 19:10 | 56 hosts without a working agent restored by serial console |

## What changes if…

**Follow-up:** “The CTO asks why we don't just require a human to review every playbook run's diff before it goes out. Would that have prevented this?”

<details>
<summary>Answer</summary>

Probably not, and it would slow everything down:
- **The diff looked reasonable.** `AllowUsers admin` reads like good hardening. Whether it excludes the automation account depends on context a reviewer may not have.
- **Reviews catch intent, not effect.** What catches the effect is a test that does what users do: open a new SSH session after the change, on a canary, with automatic rollback.
- **So the controls should be in the automation:**
  - `validate:` for syntax;
  - a fresh-login test with `rescue`;
  - rings with `serial` and `max_fail_percentage: 0`;
  - a soak period on canaries.
  Keep human review for the *design* of risky changes (S-040), not for every run.
- **And make the blast radius survivable:** every host needs a management path that doesn't depend on sshd (an agent or serial console), and it must be exercised regularly, or it won't work on the day.

**Common mistake:** treating "Permission denied" as a credentials problem and rotating keys or resetting accounts across the fleet during the incident. The keys were fine. The config excluded the user. Changing more things during the incident makes recovery harder to reason about.

</details>

## Practice and references

**Exercise:** You have an Ansible role that manages `sshd_config` with `template`. List the safeguards you'd add, in order, so that (a) a syntax error never reaches the live file, (b) a valid config that blocks the automation account is rolled back automatically, and (c) at most one host is affected before the run stops. Which of these would *not* help if the rollback task itself also loses its connection?

<details>
<summary>Answer key</summary>

1. **(a)** `validate: /usr/sbin/sshd -t -f %s` on the `template` task.
2. **(b)** In a `block`:
   - back up the current file;
   - template it (validated);
   - reload;
   - test a new login from the control node (`delegate_to: localhost`, `ssh -o ControlPath=none -o BatchMode=yes …`), with retries.

   In `rescue`: restore the backup, reload, then `fail` explicitly. A successful rescue otherwise counts as success.
3. **(c)** `serial: 1` for the first batch (or `serial: [1, 5, "20%"]`) with `max_fail_percentage: 0`.
4. **If the rollback can't connect either** (for example the reload also killed the persistent connection, or `ControlPersist` timed out), none of the in-band steps help. `rescue` doesn't run for unreachable hosts. That's why the out-of-band path (an agent such as Systems Manager, or a serial console) is part of the design, not an afterthought, and why it must be tested before the change.

Practise it safely in containers or VMs you can recreate, never against shared hosts.

</details>

**References**

- Official: [ansible.builtin.template module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/template_module.html) — Reading goal: use `validate` to test a rendered file before it replaces the live one.
- Official: [sshd(8) manual page](https://man7.org/linux/man-pages/man8/sshd.8.html) — Reading goal: read how SIGHUP reloads the configuration and what `-t` test mode checks.
- Official: [sshd_config(5) manual page](https://man7.org/linux/man-pages/man5/sshd_config.5.html) — Reading goal: learn how `AllowUsers` and `AllowGroups` restrict logins.
- Official: [AWS Systems Manager Session Manager](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager.html) — Reading goal: understand management access without inbound ports or SSH keys.
- Official: [EC2 Serial Console](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-serial-console.html) — Reading goal: know the last-resort access path that needs no networking.
- Study: [AWS Systems Manager Run Command](https://docs.aws.amazon.com/systems-manager/latest/userguide/run-command.html) — Reading goal: plan a fleet-wide restore that doesn't depend on SSH.

**Related:** [S-040 phased change across 2,000 hosts](../03-senior/S-040-ansible-phased-change-across-2000-hosts.md) · [S-041 partial failure midway](../03-senior/S-041-ansible-partial-failure-midway.md) · [L-030 automation deleted production backups](L-030-automation-deleted-production-backups-postmortem.md)
