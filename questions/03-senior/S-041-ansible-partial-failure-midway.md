# S-041 · An Ansible upgrade failed halfway through the fleet: what now?

> “Last night's Ansible run upgraded our app from 1.0 to 2.0 across the web fleet. The recap shows most hosts fine, one host failed on the data migration step, and one was unreachable. This morning some users get errors. You're on call. How do you work out what state each host is really in, get everything consistent, and stop it happening this way again?”

**ID:** S-041 · **Band:** Senior · **Technology:** Ansible · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Ansible doesn't roll back.** A failed host keeps every change made before the failing task. Hosts can end up done, half-applied or untouched, and the half-applied ones are usually the ones causing errors.
- **Survey the real state, read-only, before changing anything.** Run a quick ad-hoc check of version and config on every host. Don't trust the recap alone, and know that unreachable hosts were never touched.
- **Contain first:** take half-applied hosts out of service. Then fix the cause and re-run, but only once every step is safe to repeat. A non-idempotent step (a migration `command`) re-runs on hosts that already did it.
- **Recap semantics:**
  - `failed` and `unreachable` are different;
  - without a failure threshold, a `serial` play carries on past failures;
  - `block`/`rescue` can undo a host's changes, but a *successful* rescue counts as success, so you must fail the host deliberately.
- **Prevention:**
  - per-host rollback with `block`/`rescue`;
  - idempotent migrations;
  - `max_fail_percentage: 0` with a canary;
  - a pre-flight reachability check;
  - a state-verification task at the end.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd establish facts, without changing anything. The recap says what Ansible *tried*. I want what each host *is*. A read-only ad-hoc command across the group, printing the app version and the config mode, gives me a table. The likely picture:
- most hosts fully on 2.0;
- the failed host half-applied: the new config was written before the migration failed, but the version switch never ran, so it's 1.0 code with 2.0 config;
- the unreachable host untouched, because Ansible never connected.

The half-applied host is the most likely cause of user errors, so I'd take it out of the load balancer now. The untouched host is consistent, just old, so it can serve while we decide.

Then the cause. I'd look at the migration task's error on that host. Before re-running anything, I'd check that every step is idempotent. If the migration is a bare `command`, re-running the playbook runs it again on every host that already migrated. So I'd either guard it with `creates:` or a check, or re-run only on the hosts that need it, with `--limit`.

Once fixed: re-run on the failed and unreachable hosts, verify the same state table shows everything on 2.0, and put the host back in the pool.

To stop a repeat:
- wrap the change in `block`/`rescue`, so a host that fails mid-way restores its previous config. The rescue must end with an explicit `fail`, because a successful rescue counts as success and wouldn't stop the rollout;
- set `max_fail_percentage: 0` with a canary batch;
- add a final verification task that asserts the version and config match, so 'done' means verified.”

</details>

## How it works and why

**What a failure leaves behind.** Tasks run in order on each host. When a task fails on a host, Ansible stops running tasks on that host. Changes made by earlier tasks stay, because there's no transaction across tasks. So the dangerous state is in the *middle* of a sequence: new config written, old code still running. That's why the survey matters more than the recap.

**Failed versus unreachable.**
- **Failed:** the task ran and returned failure. Earlier tasks on that host completed.
- **Unreachable:** Ansible couldn't connect, so the host is removed from the active hosts for the rest of the run. `meta: clear_host_errors` can reactivate it within a play. Usually it simply wasn't touched.

Unreachable errors don't trigger `rescue` or `always` sections of a block.

**Why the run continued.** With `serial` and no `max_fail_percentage`, a failed host is dropped and the play goes on to the next batch (see P-041). Only a batch where every host fails stops the play.

**Blocks for per-host rollback.**
- `rescue` runs when a task in the block returns failed. It can use `ansible_failed_task` and `ansible_failed_result` to report what went wrong.
- `always` runs regardless.
- **The catch:** the docs say that if the rescue tasks succeed, Ansible reverts the failed status and continues as if the original task had succeeded. The rescued task doesn't trigger `max_fail_percentage` or `any_errors_fatal`. A rollback that should halt the rollout must end with `ansible.builtin.fail`.

**Idempotence and re-runs.** Re-running after a partial failure is the normal recovery, *if* every task is idempotent. Modules like `copy` report `ok` on hosts already done. A bare `command` always runs again (see F-041).

The diagram is the incident flow.

```mermaid
flowchart TD
  R["recap: 6 ok, 1 failed,<br/>1 unreachable"] -->|"read-only ad-hoc survey"| S["state table per host"]
  S --> D["done: 2.0 + v2 config"]
  S --> H["half-applied: 1.0 code + v2 config<br/>(failed host)"]
  S --> U["untouched: 1.0 + legacy<br/>(unreachable host)"]
  H -->|"contain"| LB["remove from load balancer"]
  LB -->|"fix cause, make migration idempotent"| RR["re-run with --limit<br/>failed + unreachable hosts"]
  U --> RR
  RR -->|"verify same survey"| OK["all hosts 2.0 + v2;<br/>back in pool"]
  D -.->|"must not re-run<br/>non-idempotent steps"| RR
  classDef info fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class R,S info
  class D,OK good
  class H,LB bad
  class U,RR warn
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, web1–web8 on 1.0 with `mode=legacy`). The upgrade play, with `serial: 3` and no threshold, has three tasks: write the new config, run a "migration" (`command`, made to fail on web3), and switch the version. web5 was stopped to make it unreachable.

**The night's recap:**

```text
fatal: [web3]: FAILED!
fatal: [web5]: UNREACHABLE!
web1 : ok=3  changed=3  unreachable=0  failed=0
web3 : ok=1  changed=1  unreachable=0  failed=1
web5 : ok=0  changed=0  unreachable=1  failed=0
web6 : ok=3  changed=3  unreachable=0  failed=0      (web2, web4, web7, web8 the same as web1)
```

**Morning survey** (read-only; `shell` is used only for the `echo $(cat …)` formatting):

```text
$ ansible web -m ansible.builtin.shell -a 'echo "$(cat /etc/app-version) $(cat /etc/app-mode.conf)"'
web1  2.0 mode=v2
web2  2.0 mode=v2
web3  1.0 mode=v2        <- half-applied: new config, old version
web4  2.0 mode=v2
web5  1.0 mode=legacy    <- untouched
web6  2.0 mode=v2
web7  2.0 mode=v2
web8  2.0 mode=v2
```

**A careless re-run** of the same playbook, after fixing web3's problem:

```text
web1 : ok=3  changed=1        <- the migration command ran AGAIN on an already-migrated host
web3 : ok=3  changed=2
web5 : ok=3  changed=3
… every done host: changed=1
```

The `copy` tasks were idempotent and reported `ok`. The migration `command` wasn't, and it ran a second time on all six hosts that had already completed it. With a real migration, that could corrupt data. Guard it first, for example with `creates: /var/lib/app/migrated-2.0` written by the migration, or re-run with `--limit web3,web5`.

**Prevention: per-host rollback with `block`/`rescue`:**

```yaml
- name: Upgrade, or put the host back as it was
  block:
    - name: Back up current config
      ansible.builtin.copy: {src: /etc/app-mode.conf, dest: /etc/app-mode.conf.pre-2.0, remote_src: true}
    - name: Write new config format
      ansible.builtin.copy: {dest: /etc/app-mode.conf, content: "mode=v2\n"}
    - name: Run data migration
      ansible.builtin.command: /opt/app/bin/migrate --to 2.0
      args: {creates: /var/lib/app/migrated-2.0}
    - name: Switch version
      ansible.builtin.copy: {dest: /etc/app-version, content: "2.0\n"}
  rescue:
    - name: Restore previous config
      ansible.builtin.copy: {src: /etc/app-mode.conf.pre-2.0, dest: /etc/app-mode.conf, remote_src: true}
    - name: Fail the host after rollback so the run stops
      ansible.builtin.fail:
        msg: "{{ inventory_hostname }}: migration failed at '{{ ansible_failed_task.name }}'; config restored, still on 1.0"
```

The lab version (with the migration forced to fail on web3, and `max_fail_percentage: 0` on the play):

```text
TASK [Back up current config]       changed: [web3]
TASK [Write new config format]      changed: [web3]
TASK [Run data migration]           fatal: [web3]: FAILED! … 'failed_when' expression evaluated to 'True'
TASK [Restore previous config]      changed: [web3]
TASK [Fail the host after rollback] fatal: [web3]: FAILED! => web3: migration failed at 'Run data migration (fails on bad_hosts)'; config restored, still on 1.0
web3 : ok=3  changed=3  failed=1  rescued=1
web3 now: 1.0 / mode=legacy
```

The host is consistent again (old version, old config), the failure is explicit, and the threshold stops the rollout.

## What changes if…

**Follow-up:** “The migration changed a shared database, not just the host. Does `block`/`rescue` still protect you?”

<details>
<summary>Answer</summary>

Only partly. `rescue` restores what the playbook knows how to restore on *that host*. A shared database migration is a change to a different system, and often a one-way one:
- **Make the migration backward compatible** (expand, then contract): add new columns or tables that the old version ignores, so 1.0 and 2.0 can run side by side while hosts are mixed. Remove old structures only after every host is on 2.0.
- **Run it once, not per host.** Use `run_once: true`, or put it in a separate play against one host or the database, before the app rollout, with its own backup and verification.
- **Plan the database rollback separately:** a tested restore or reverse migration, with a decision point. A per-host `rescue` can't undo it.

The host-level rollback then only has to handle config and code, which it can do safely.

**Common mistake:** re-running the whole playbook against the whole fleet as the first response. It "fixes" the failed host, but repeats every non-idempotent step everywhere and hides the evidence of what state the hosts were in.

</details>

## Practice and references

**Exercise:** After a run, the recap shows: hosts a–f `failed=0`; host g `failed=1` on task 4 of 6; host h `unreachable=1`. List, for each group, which tasks ran, what you'd check before re-running, and the exact `ansible-playbook` options you'd use for the re-run.

<details>
<summary>Answer key</summary>

- **a–f:** all six tasks ran. Check that the final state is correct with a read-only survey. Don't re-run them unless the survey shows drift.
- **g:** tasks 1–3 ran and changed things, task 4 failed, and tasks 5–6 never ran. g is half-applied. Check task 4's error, take g out of service if it's serving traffic, and confirm tasks 1–3 are idempotent (they'll run again).
- **h:** nothing ran. Check connectivity (SSH, DNS, host up) before re-running. Unreachable means untouched, not failed.
- **Re-run:** `ansible-playbook upgrade.yml --limit g,h`, optionally first with `--check --diff --limit g` (F-042) to see what would change. Then re-survey every host.
- If any task is non-idempotent (`command`/`shell` without `creates` or `changed_when`), fix it before re-running, even with `--limit`.

</details>

**References**

- Official: [Blocks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_blocks.html) — Reading goal: learn `rescue`, `always`, `ansible_failed_task`, and why a successful rescue counts as success.
- Official: [Error handling in playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_error_handling.html) — Reading goal: understand unreachable hosts, `max_fail_percentage` and `any_errors_fatal`.
- Official: [ansible.builtin.command module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/command_module.html) — Reading goal: use `creates` to make a one-time step safe to re-run.
- Study: [Introduction to ad hoc commands](https://docs.ansible.com/projects/ansible/latest/command_guide/intro_adhoc.html) — Reading goal: run quick, read-only surveys across a group.

**Related:** [P-041 rolling update with serial and max_fail_percentage](../02-practitioner/P-041-ansible-rolling-update-serial-max-fail-percentage.md) · [F-041 idempotence: shell versus modules](../01-foundations/F-041-ansible-idempotence-shell-versus-module.md) · [S-042 playbook performance tuning](S-042-ansible-playbook-performance-tuning.md)
