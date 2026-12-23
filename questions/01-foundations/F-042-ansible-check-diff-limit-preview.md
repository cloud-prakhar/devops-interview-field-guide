# F-042 · Preview an Ansible change safely with --check, --diff and --limit

> “You've changed a template in a playbook that manages forty web servers: one setting in the app's config file. Before anything touches production, your lead asks you to show exactly what will change, on one server first. Which flags do you use, what will the output show, and what can't check mode tell you?”

**ID:** F-042 · **Band:** Foundations · **Technology:** Ansible · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **`--check` predicts without changing anything.** Modules that support check mode report what they *would* do.
- **`--diff` shows the before and after** for files (templates, `lineinfile`, `copy`). Use it with `--limit` on one host, because the output is large.
- **`--limit` narrows the run.** Confirm the target list first with `--list-hosts`, which contacts nothing.
- **Check mode's limits:**
  - `command` and `shell` tasks are skipped, so anything that depends on their registered output can fail or mislead;
  - handlers are skipped;
  - later tasks see the *current* state, not the predicted one.
- **The safe sequence:** preview on one host, apply to that host as a canary, then roll out to the rest. Use `diff: false` on tasks that would print secrets.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd first check which hosts I'm about to touch: `ansible-playbook app.yml --limit web1 --list-hosts`. That runs nothing and contacts no servers.

Then the preview: `ansible-playbook app.yml --check --diff --limit web1`. `--check` makes Ansible simulate: modules that support check mode work out whether they'd change anything and report `changed` without doing it. `--diff` prints a unified diff of the file, so my lead sees the exact line that changes, for example `-log_level=info` and `+log_level=debug`. I limit it to one host because diff output is large.

I'd also say what check mode can't tell us. `command` and `shell` tasks are skipped, because Ansible can't know what they'd do. So if a later task uses their registered output, it can fail in check mode, or show nothing. For a read-only command I'd set `check_mode: false` and `changed_when: false`, so it runs even in check mode. Handlers don't run either, so a reload that would happen in a real run isn't tested. It's a simulation, not a dry run of the real system.

Then I'd apply to web1 for real as a canary, check the app, and roll out to the rest with `--limit 'web:!web1'`, or in batches with `serial` (see P-041).”

</details>

## How it works and why

**Check mode.** The Ansible docs describe check mode as just a simulation. Modules that support it compare the current state with the desired one and report `changed` without acting. Modules that don't support it are skipped: `command` and `shell` are skipped unless you use `creates`/`removes` or force them to run. That has two consequences:
- **No results to register.** A task that uses a skipped task's registered result has nothing to work with. The docs warn that check mode won't produce output for tasks whose conditionals depend on registered variables.
- **Later tasks see today's state.** A task that reads a file after a template "changed" it in check mode reads the *old* file, because nothing was written.

**Controlling check mode per task:**
- `check_mode: false` forces a task to run for real even under `--check`. Use it only for read-only commands.
- `check_mode: true` forces a task to always simulate.
- The magic variable `ansible_check_mode` lets you skip a task with `when: not ansible_check_mode`.

**Diff mode.** `--diff` asks modules to report before and after content. It's most useful for file modules such as `template`, but others (for example `user`) can show changes too. The docs note that diff output is large, so it's best used against a single host, which is exactly what `--check --diff --limit host` does. Because a diff can reveal sensitive values, set `diff: false` on tasks that render secrets.

**`--limit` and patterns.** `--limit` applies a host pattern on top of the play's `hosts:`, for example a single host, a group, or `web:!web1`. `--list-hosts` prints the result without running anything.

The diagram is the safe sequence.

```mermaid
flowchart LR
  E["edit template<br/>or vars"] -->|"--limit web1 --list-hosts"| L["confirm targets<br/>(no connection)"]
  L -->|"--check --diff --limit web1"| P["preview: diff,<br/>changed count"]
  P -->|"looks right"| C["apply to web1<br/>(canary), verify app"]
  P -.->|"unexpected diff"| E
  C -->|"--limit 'web:!web1'<br/>or serial batches"| R["roll out to the rest"]
  C -.->|"app unhealthy"| B["revert in Git,<br/>re-run on web1"]
  classDef step fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef safe fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class E,L,P step
  class C,R safe
  class B bad
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, four web containers already configured with `log_level=info`). The playbook renders `/etc/app.conf` from a template and notifies a reload handler. A `command` task then reads the file back, and a `debug` task prints its first line:

```yaml
    - name: Render app config
      ansible.builtin.template:
        src: templates/app.conf.j2
        dest: /etc/app.conf
        mode: "0644"
      notify: Reload app
    - name: Read back the config
      ansible.builtin.command: cat /etc/app.conf
      register: conf
    - name: Show first line
      ansible.builtin.debug:
        msg: "{{ conf.stdout_lines[0] }}"
```

**1. Preview on one host:** `ansible-playbook app.yml --check --diff --limit web1 -e log_level=debug`

```text
TASK [Render app config]
--- before: /etc/app.conf
+++ after: /root/.ansible/tmp/…/app.conf.j2
@@ -1,3 +1,3 @@
 # Managed by Ansible
 max_conn=100
-log_level=info
+log_level=debug
changed: [web1]

TASK [Read back the config]
skipping: [web1]

TASK [Show first line]
[ERROR]: Task failed: … Error while resolving value for 'msg': … object has no element 0
fatal: [web1]: FAILED!
PLAY RECAP: web1 : ok=1  changed=1  failed=1  skipped=1
```

The diff is exactly what we wanted. The failure is check mode's trap: the `command` task was skipped, so `conf.stdout_lines` was empty.

**2. Fix the read-only task, so it runs in check mode and never counts as a change:**

```yaml
    - name: Read back the config
      ansible.builtin.command: cat /etc/app.conf
      register: conf
      check_mode: false
      changed_when: false
```

```text
TASK [Read back the config]     ok: [web1]
TASK [Show first line]          ok: [web1] => { "msg": "# Managed by Ansible" }
RUNNING HANDLER [Reload app]    skipping: [web1]
PLAY RECAP: web1 : ok=3  changed=1  failed=0  skipped=1
```

On web1, the file still said `log_level=info` and the handler's marker file didn't exist, so nothing was changed. Notice the handler was notified but skipped. A real run would reload the app, and check mode didn't test that.

**3. Canary, then the rest:**

```text
$ ansible-playbook app.yml --diff --limit web1 -e log_level=debug
changed: [web1]                         (template)
RUNNING HANDLER [Reload app]  changed: [web1]
web1 : ok=4  changed=2  failed=0
$ tail -1 /etc/app.conf  ->  log_level=debug

$ ansible-playbook app.yml --limit 'web:!web1' --list-hosts
    hosts (3):
      web3
      web4
      web2
```

## What changes if…

**Follow-up:** “Check mode said `changed=1` on web1, but the real run on web1 failed. How can that happen, and what would you look at?”

<details>
<summary>Answer</summary>

Check mode only predicts what modules *would* do. It doesn't run everything a real run does:
- **Skipped commands and handlers.** A `command` task or a handler (for example a config test or a service reload) that only runs for real can fail on the new config. The reload is the classic case: the file was valid YAML for Ansible, but the app rejects it.
- **Dependencies between tasks.** In a real run, task 2 sees task 1's change. In check mode it doesn't. A task that installs a package and a later task that configures it can look fine in check mode and fail for real, or the reverse.
- **Modules without check mode support** are skipped, so their errors never appear.

Look at the failing task's error. Add validation where the module supports it, such as `validate:` on `template` to test the config before it's moved into place (L-042 shows it for sshd). And keep the canary step: it exists because check mode can't catch everything.

**Common mistake:** running `--check --diff` against the whole fleet and calling it reviewed. The output is too large to read, and a "clean" check doesn't prove the real run will work. Preview one host carefully, then canary.

</details>

## Practice and references

**Exercise:** A playbook has three tasks: (1) `apt` installs `nginx`, (2) `template` writes `/etc/nginx/conf.d/app.conf`, (3) `command: nginx -t` with `register: t`, followed by a `debug` of `t.stdout`. On a fresh host where nginx isn't installed, predict what `--check` reports for each task. Which task would you mark `check_mode: false`, and is that safe?

<details>
<summary>Answer key</summary>

- **Task 1 (`apt`)** supports check mode and reports `changed` ("would install"). nginx is *not* installed.
- **Task 2 (`template`)** reports `changed`, even though `/etc/nginx/conf.d` doesn't exist yet. In the lab, `template` under `--check` into a missing directory reported `CHANGED`. The same task run for real failed with `Destination directory /etc/nginx/conf.d does not exist`. Here the real run works only because task 1 installs nginx, which creates the directory. If the order were wrong, check mode wouldn't warn you. That's the task-dependency limit.
- **Task 3 (`command`)** is skipped in check mode, so the `debug` of `t.stdout` fails or prints nothing.
- **`check_mode: false` on `nginx -t`** is safe in the sense that it's read-only. But on a fresh host it would fail, because nginx isn't installed yet in check mode. So combine it with `when: not ansible_check_mode`, or accept that check mode can't fully preview a fresh install. Use a throwaway host or container for that instead.
- Lesson: check mode is most reliable for *changes to existing, configured hosts*, which is exactly the "edit a template on forty servers" case.

</details>

**References**

- Official: [Validating tasks: check mode and diff mode](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html) — Reading goal: learn what check mode simulates, `check_mode: true/false`, and `diff: false` for sensitive tasks.
- Official: [ansible-playbook command line](https://docs.ansible.com/projects/ansible/latest/cli/ansible-playbook.html) — Reading goal: find `--check`, `--diff`, `--limit` and `--list-hosts`.
- Official: [ansible.builtin.template module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/template_module.html) — Reading goal: see `validate` for testing a rendered file before it is put in place.
- Study: [Patterns: targeting hosts and groups](https://docs.ansible.com/projects/ansible/latest/inventory_guide/intro_patterns.html) — Reading goal: write `--limit` patterns such as `web:!web1`.

**Related:** [F-041 idempotence: shell versus modules](F-041-ansible-idempotence-shell-versus-module.md) · [F-040 inventory, ad-hoc and playbooks](F-040-ansible-inventory-ad-hoc-versus-playbook.md) · [F-028 read a Terraform plan](F-028-read-a-terraform-plan-update-versus-replace.md)
