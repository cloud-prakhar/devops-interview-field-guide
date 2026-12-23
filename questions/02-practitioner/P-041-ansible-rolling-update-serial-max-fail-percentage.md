# P-041 · Roll out an Ansible change in batches that stops when hosts fail

> “Our app playbook updates all eight web servers at once. Last month a bad release broke every one of them in thirty seconds. Change the playbook so it updates a canary first, then small batches, and stops automatically if the new version fails health checks. Show me the keywords, and prove that it actually stops.”

**ID:** P-041 · **Band:** Practitioner · **Technology:** Ansible · **Style:** Hands-on · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **`serial` sets the batch size.** It can be a number, a percentage, or a list such as `[1, 3, "100%"]` for a canary first. Each batch finishes the whole play before the next one starts.
- **Ansible's default isn't "stop on failure".** With `serial` and no threshold, a failed host is dropped and the rollout carries on. Only a batch where *every* host fails stops it.
- **`max_fail_percentage` applies per batch, and must be *exceeded*.** With batches of 4, a value of 50 tolerates 2 failures. Use 49 to stop at 2, or 0 to stop at the first failure.
- **The health check must be a task that fails.** For example `uri` against a health endpoint, with retries. Without one, "success" just means the files were copied.
- **Failed hosts already have the new version.** The batch has to be taken out of the load balancer (`delegate_to`) before the change, and the team needs a rollback plan.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Three changes to the play.

First, batching: `serial: [1, 3, "100%"]`. One canary host, then three, then everything that's left. Each batch runs every task in the play before the next batch starts.

Second, a real health check as the last task: a `uri` call to the app's health endpoint with a few retries. That's what turns a broken release into a failed task.

Third, a failure threshold: `max_fail_percentage: 0`. The default surprises people. With `serial` and no threshold, if one host in a batch fails, Ansible just drops that host and keeps going with the next batch. It only stops by itself if a whole batch fails. With a threshold of 0, any failure in a batch stops the remaining batches. The rule is 'exceeded, not equalled', so if I wanted to tolerate one failure in four, I'd use 25, and to stop at two failures out of four, 49 rather than 50.

Then I'd prove it in a test environment by making the health check fail on one host and checking that later batches keep the old version.

Two more things for production. Take each host out of the load balancer before changing it, and put it back after the health check. That's a `delegate_to` task. And remember that hosts that failed already have the new version. Either roll them back with the previous version, or leave them out of the pool until someone looks.”

</details>

## How it works and why

**Batches.** By default a play runs each task across all hosts in parallel (up to `forks`). With `serial`, Ansible completes the whole play on one batch before starting the next. You can give a number, a percentage, or a list of numbers or percentages for growing batches. After the list is used up, every following batch uses the last value, or takes all remaining hosts if fewer are left. In the output, each batch appears as its own `PLAY [...]` header.

**What stops a rolling play.** It depends on what you configure:

| Configuration | One host in a batch fails | Every host in a batch fails |
| --- | --- | --- |
| `serial`, no threshold | Host dropped; next batches continue | Play stops (observed in the lab) |
| `max_fail_percentage: 0` | Remaining batches cancelled | Remaining batches cancelled |
| `max_fail_percentage: N` | Stops only if the failed share of the batch is greater than N% | Stops |
| `any_errors_fatal: true` | Finishes the failing task on the current batch, then stops | Stops |

The Ansible docs state that `max_fail_percentage` applies to each batch when used with `serial`, and that the percentage must be exceeded, not equalled. Their example is batches of 4 where you want to stop at 2 failures, so you set 49, not 50.

**Draining from a load balancer.** The delegation docs show the pattern: inside a `serial` play, a task with `delegate_to` runs on another machine, for example the load balancer or the control node, to take the current host out of the pool before the change. A matching task puts it back after the health check passes.

The diagram shows one rollout with the canary and the stop condition.

```mermaid
flowchart LR
  S["start: 8 web hosts<br/>serial [1, 3, 100%]"] --> B1["batch 1: web1<br/>drain, deploy, health check"]
  B1 -->|"healthy"| B2["batch 2: 3 hosts"]
  B1 -.->|"failed > max_fail_percentage"| STOP["stop: remaining hosts<br/>keep old version"]
  B2 -->|"healthy"| B3["batch 3: remaining 4"]
  B2 -.->|"failed"| STOP
  B3 --> DONE["all hosts on new version"]
  STOP -->|"roll back failed hosts<br/>or keep them out of the pool"| RB["recovery"]
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef step fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class S,B1,B2,B3 step
  class DONE ok
  class STOP,RB bad
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, eight Debian containers web1–web8). The play writes a version marker, then runs a "health check" that fails on the hosts listed in `bad_hosts`. Batch size and threshold come from variables, so each scenario uses the same file:

```yaml
- name: Rolling app update
  hosts: web
  become: true
  gather_facts: false
  serial: "{{ batch | default(2) }}"
  max_fail_percentage: "{{ mfp | default(100) }}"
  tasks:
    - name: Deploy new version marker
      ansible.builtin.copy:
        dest: /etc/app-version
        content: "{{ version }}\n"
    - name: Health check (fails on hosts listed in bad_hosts)
      ansible.builtin.command: /bin/true
      failed_when: inventory_hostname in (bad_hosts | default('')).split(',')
      changed_when: false
```

Before each scenario, every host was reset to version 1.0. "Result" shows `/etc/app-version` on each host afterwards.

| Scenario | Failing hosts | Result |
| --- | --- | --- |
| B: `serial: 2`, threshold line removed | web3 | **All 8 on 2.0.** web3 failed and was dropped, and the rollout carried on |
| C: `serial: 2`, threshold line removed | web3, web4 (a whole batch) | web1–web4 on 2.0, **web5–web8 still 1.0**. Play stopped |
| D: `serial: 2`, `max_fail_percentage: 0` | web3 | web1–web4 on 2.0, **web5–web8 still 1.0**. `NO MORE HOSTS LEFT` |
| E: `serial: 4`, `max_fail_percentage: 50` | web1, web2 (2 of 4) | **All 8 on 2.0.** 50% wasn't *exceeded* |
| F: `serial: 4`, `max_fail_percentage: 49` | web1, web2 | web1–web4 on 2.0, **web5–web8 still 1.0** |

Three things the table shows:
- **Scenario B is the dangerous default.** One bad host per batch never stops anything.
- **In D, web4 still got 2.0.** It was in the same batch as the failing web3, and the batch finishes before the threshold is checked.
- **In every case, the failed hosts themselves have 2.0.** The deploy task ran before the health check. Recovery has to deal with them.

**Canary list** (`-e '{"batch": [1, 3, "100%"]}'`, `max_fail_percentage: 0`, no failures):

```text
batch 1: web1
batch 2: web3 web4 web2
batch 3: web5 web8 web6 web7
```

Within a batch, hosts run in parallel, so they finish in any order.

**A production-shaped version of the play** (illustrative; the pool commands are placeholders):

```yaml
- name: Rolling app update
  hosts: web
  become: true
  serial: [1, 3, "100%"]
  max_fail_percentage: 0
  pre_tasks:
    - name: Take host out of the load balancer pool
      ansible.builtin.command: /usr/local/bin/lb-pool remove {{ inventory_hostname }}
      delegate_to: lb1
  roles:
    - app
  tasks:
    - name: Health check the new version
      ansible.builtin.uri:
        url: "http://{{ inventory_hostname }}:8080/health"
        status_code: 200
      register: health
      retries: 10
      delay: 3
      until: health.status == 200
  post_tasks:
    - name: Put host back in the pool
      ansible.builtin.command: /usr/local/bin/lb-pool add {{ inventory_hostname }}
      delegate_to: lb1
```

If the health check fails, the play stops for that host before `post_tasks`, so the broken host stays out of the pool.

## What changes if…

**Follow-up:** “The canary passes, but in batch 2 one of three hosts fails because of a disk problem unrelated to the release. With `max_fail_percentage: 0` the whole rollout stops. Is that the right setting?”

<details>
<summary>Answer</summary>

It depends on what a stopped rollout costs compared with a bad release spreading:
- **For risky changes** (new app versions, config with wide impact), stopping on any failure is right. A human looks, sees it's the disk, and re-runs with `--limit '!web3'`, or fixes the disk and re-runs. Ansible's idempotence means hosts already done report `ok`.
- **For routine changes on a large fleet**, a small tolerance avoids stopping for unrelated faults. For example `max_fail_percentage: 10` with batches of 20 tolerates 2 failures per batch and stops at 3.
- **Whatever the setting, read the recap.** Hosts that failed are listed. Once they're fixed, a re-run with `--limit` and an explicit host list finishes them.

The key is that the threshold is a decision, written down for each playbook, not Ansible's default.

**Common mistake:** adding `serial` and assuming the rollout will now stop on failure. Without `max_fail_percentage` (or `any_errors_fatal`), the lab's scenario B is what happens: a failed host is quietly dropped and every other host gets the change.

</details>

## Practice and references

**Exercise:** You have 20 web servers. You want: 1 canary, then batches of 25%, and to stop if more than one host in any batch fails. Write the `serial` and `max_fail_percentage` values, and say what happens if 2 of the 5 hosts in the second batch fail.

<details>
<summary>Answer key</summary>

- `serial: [1, "25%"]`. The canary, then batches of 25% of 20 = 5 hosts. The last value repeats until all hosts are done: 1 + 5 + 5 + 5 + 4 = 20.
- "More than one host in a batch of 5" means 2 failures should stop the run. 2/5 = 40%, and the percentage must be *exceeded*, so any value from 20 up to 39 works. **`max_fail_percentage: 20`** is the clearest: 1 failure is exactly 20%, which doesn't exceed it, and 2 failures is 40%, which does.
- With 2 failures in batch 2, that batch finishes and then the play stops. The canary and batch 2's 5 hosts have the new version (including the 2 failed ones). The other 14 keep the old version.
- On the canary batch, a single failure is 100% of a batch of 1, so any threshold under 100 stops there. That's what you want from a canary.

Test it with a deliberately failing health check (`failed_when` on chosen hostnames) in a lab before trusting it.

</details>

**References**

- Official: [Controlling playbook execution: strategies and more](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_strategies.html) — Reading goal: learn `serial` as a number, a percentage and a list, and how batches run.
- Official: [Error handling in playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_error_handling.html) — Reading goal: read `max_fail_percentage` (per batch, exceeded not equalled) and `any_errors_fatal`.
- Official: [Controlling where tasks run: delegation](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_delegation.html) — Reading goal: see the load balancer pool example with `serial` and `delegate_to`.
- Study: [ansible.builtin.uri module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/uri_module.html) — Reading goal: write a health check with `status_code`, `retries` and `until`.

**Related:** [P-040 roles, handlers and variable precedence](P-040-ansible-roles-handlers-variable-precedence.md) · [F-042 preview with --check and --diff](../01-foundations/F-042-ansible-check-diff-limit-preview.md)
