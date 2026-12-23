# S-042 · Our Ansible run takes three hours: make it faster without making it riskier

> “Our baseline-configuration playbook runs nightly against 1,200 Linux hosts and now takes about three hours, so it overlaps the morning deploy window. Nobody wants to drop any of the checks. How would you find where the time goes, and what would you change? Show me numbers, not guesses.”

**ID:** S-042 · **Band:** Senior · **Technology:** Ansible · **Style:** Hands-on · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Performance · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **Measure first.** Use per-task timing (the `ansible.posix.profile_tasks` callback) and a run on a representative subset, so you know whether time goes into connections, facts, a few slow tasks or sheer host count.
- **Parallelism is the big lever.** `forks` defaults to 5, so 1,200 hosts run five at a time. Raising it is often the largest single win, limited by the control node's CPU and memory and by what shared dependencies (package mirrors, APIs) can take.
- **Fewer round trips per task:**
  - **pipelining**, which needs `requiretty` off in sudoers when using `become`;
  - **SSH connection reuse** (`ControlPersist`, on by default);
  - **fewer tasks**: list arguments instead of loops, templates instead of many `lineinfile` calls.
- **Facts:** don't gather what you don't use (`gather_facts: false`, `gather_subset`), or cache them (`gathering = smart` with a persistent cache plugin).
- **Keep safety:** don't remove `serial` and failure thresholds to gain speed. Async is for long-running tasks; the `free` strategy only helps when hosts differ in speed. Re-measure after every change.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start with data. I'd turn on the `profile_tasks` callback, which prints how long each task took, and time a run against a slice of hosts, say 50, with the current settings. That tells me whether it's a few slow tasks, fact gathering, or simply per-task overhead multiplied by 1,200 hosts.

Usually the first finding is parallelism. Ansible's default is five forks: it works on five hosts at a time. At 1,200 hosts that's 240 rounds of every task. Raising forks to, say, 50 or 100 is often the biggest win, as long as the control node has the CPU and memory, and as long as anything the hosts all hit, like a package mirror, can take the load. I'd increase it in steps and watch both.

Second, round trips. Without pipelining, every module run is several SSH operations: make a temp directory, copy the module, run it, clean up. Pipelining sends the module over the existing connection instead. In a small lab it cut SSH operations for one host from 83 to 33 for the same playbook. It needs `requiretty` disabled in sudoers, so I'd check that first. SSH ControlPersist is already on by default, so connections are reused.

Third, the playbook itself: facts gathered but never used, loops over packages that the module could take as a list, dozens of `lineinfile` calls that could be one template. Each task costs a round trip per host.

What I wouldn't do is remove `serial` or the failure thresholds just to go faster. I'd also check that the run fits its window with room to spare, and re-measure after each change, so we know which one actually helped.”

</details>

## How it works and why

**Where time goes in a run.** With the default `linear` strategy, each task runs on every host in the batch, `forks` hosts at a time, before the next task starts. Total time is roughly:

> (number of tasks) × (hosts ÷ forks) × (time per task per host), plus fact gathering.

Each term is a lever.

**Forks.** `DEFAULT_FORKS` is the maximum number of parallel processes Ansible uses to run tasks on target hosts. The default is 5. Each fork is a process on the control node, so memory and CPU there set the ceiling. Shared back ends (repositories, an API, a secrets store) may need protecting with `throttle` on specific tasks.

**Pipelining.** The configuration reference says pipelining reduces the number of network operations needed to run a module, by executing many modules without an actual file transfer, and that it can give a very significant performance improvement. It's disabled by default because, with `sudo`, it requires `requiretty` to be disabled in `/etc/sudoers` on all managed hosts.

**Connection reuse.** The `ssh` connection plugin's default `ssh_args` are `-C -o ControlMaster=auto -o ControlPersist=60s`, so one SSH connection per host is kept open and reused by later tasks.

**Facts.** Gathering runs a module on every host at the start of each play. Options:
- `gather_facts: false` when the play doesn't use facts;
- `gather_subset` to gather only what you need;
- a persistent cache plugin with `gathering = smart` or `explicit`. The docs suggest that with thousands of hosts you can cache facts nightly and then manage configuration on smaller sets of servers.

**Task count and shape.**
- A loop over 20 packages is 20 module runs per host. Passing the list to the package module once is one run.
- Many `lineinfile` edits to one file are better as one `template`.
- Long-running tasks (large downloads, a slow script) can run with `async` and `poll: 0`, then be checked later, so they don't hold a fork.

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1). The control node runs in a container on the same machine as eight Debian SSH containers (web1–web8). The playbook has 10 small tasks (5 `copy` in a loop, 2 `file`, `lineinfile`, `stat`, `ping`) with `become`. The hosts were converged first, so every timed run makes no changes. Times are wall-clock for three runs and include about 1.0 s of control-container start-up.

| Settings | Runs (s) | vs default |
| --- | --- | --- |
| forks=1, pipelining off, facts on | 50.7, 49.5, 50.3 | 3.2× slower |
| **forks=5 (default)**, pipelining off, facts on | 15.1, 16.3, 15.4 | baseline |
| forks=8, pipelining off, facts on | 9.7, 9.6, 11.3 | 1.5× faster |
| forks=8, pipelining on, facts on | 8.1, 8.2, 9.0 | 1.9× faster |
| forks=8, pipelining on, facts off (`-e facts=false`) | 7.4, 7.3, 7.2 | 2.1× faster |

**SSH operations for one host** (`-vvv`, counting `SSH: EXEC` lines, same playbook on web1):

```text
pipelining=False: 83
pipelining=True:  33
```

On a local network these round trips are cheap, which is why pipelining saved about 1.5 s here. Over a WAN, with 50–100 ms per round trip and 1,200 hosts, 50 fewer operations per host is the difference that matters.

**Before you raise forks.** The lab can't show it with eight hosts, but forks are processes on the control node. Watch its memory and CPU as you step up (for example 5 → 25 → 50 → 100), and stop when the run stops getting faster or the node starts to swap.

**Rough model for the nightly run** (illustrative numbers):

| | Today | After |
| --- | --- | --- |
| Hosts | 1,200 | 1,200 |
| forks | 5 | 50 |
| Rounds per task | 240 | 24 |
| Tasks | 60 | 40 (loops collapsed, lineinfiles merged into templates) |
| Seconds per task per round | 0.75 | 0.5 (pipelining) |
| Estimated time | 60 × 240 × 0.75 ≈ 3.0 h | 40 × 24 × 0.5 ≈ 8 min, plus facts |

The model ignores slow outliers, so expect the real run to be longer. The `profile_tasks` output from a 50-host test run tells you which tasks to attack first.

## What changes if…

**Follow-up:** “After raising forks to 100, the run is faster, but the internal package mirror falls over at 01:00 every night and some hosts fail the `apt` task. What now?”

<details>
<summary>Answer</summary>

The bottleneck moved from Ansible to a shared dependency. Protect it without giving up the parallelism everywhere else:
- **`throttle: 10`** on the package task limits how many hosts run *that task* at once, while other tasks keep using 100 forks.
- **Retries with delay** on the package task (`retries`, `delay`, `until`) absorb brief overloads.
- **Spread the load:** stagger the package updates into their own play or night, or use more than one mirror.
- **Tell the mirror's owners.** Their capacity is part of the run's design now, and they may want to scale it.

Then re-measure. The goal is a run that fits its window reliably, not the highest fork count.

**Common mistake:** "speeding up" by switching to `strategy: free` and removing `serial`. `free` lets fast hosts race ahead, which helps when hosts differ in speed but not when they're uniform. Removing `serial` turns a staged change into an all-at-once change, trading safety for minutes (see P-041).

</details>

## Practice and references

**Exercise:** A playbook has 30 tasks, including a loop that installs 15 packages one at a time, and runs against 400 hosts with default settings. Each task takes about 1 second per host. Estimate the run time. Then estimate it after (a) collapsing the loop into one task, (b) raising forks to 40, (c) both. What would you check before applying (b)?

<details>
<summary>Answer key</summary>

- **Task count:** the loop counts as 15 module runs, so the playbook does 29 + 15 = 44 runs per host.
- **Default (5 forks):** 400/5 = 80 rounds × 44 runs × 1 s ≈ 3,520 s ≈ **59 min**, plus facts.
- **(a) Loop collapsed:** 30 runs → 80 × 30 ≈ 2,400 s ≈ **40 min**.
- **(b) forks 40:** 400/40 = 10 rounds × 44 ≈ 440 s ≈ **7.3 min**.
- **(c) both:** 10 × 30 ≈ 300 s ≈ **5 min**.
- **Before (b):**
  - the control node's memory and CPU at 40 processes;
  - whether any task hits a shared service that can't take 40 at once (add `throttle` there);
  - that `serial` and `max_fail_percentage` still express the rollout policy you want.
- Then run it with `profile_tasks` on a subset to check the estimate.

</details>

**References**

- Official: [Controlling playbook execution: strategies and more](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_strategies.html) — Reading goal: learn the default of 5 forks, strategies and `throttle`.
- Official: [Ansible configuration settings](https://docs.ansible.com/projects/ansible/latest/reference_appendices/config.html) — Reading goal: read `DEFAULT_FORKS`, `ANSIBLE_PIPELINING` (and its `requiretty` caveat) and `DEFAULT_GATHERING`.
- Official: [Discovering variables: facts and magic variables](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_vars_facts.html) — Reading goal: use `gather_facts`, `gather_subset` and fact caching.
- Official: [ansible.builtin.ssh connection](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/ssh_connection.html) — Reading goal: see the default `ControlPersist` settings.
- Study: [ansible.posix.profile_tasks callback](https://docs.ansible.com/projects/ansible/latest/collections/ansible/posix/profile_tasks_callback.html) — Reading goal: enable per-task timing to find slow tasks.

**Related:** [P-041 rolling update with serial and max_fail_percentage](../02-practitioner/P-041-ansible-rolling-update-serial-max-fail-percentage.md) · [F-041 idempotence: shell versus modules](../01-foundations/F-041-ansible-idempotence-shell-versus-module.md)
