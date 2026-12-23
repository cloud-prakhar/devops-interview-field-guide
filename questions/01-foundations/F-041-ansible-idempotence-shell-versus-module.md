# F-041 · Make an Ansible task idempotent: shell commands versus modules

> “A teammate's playbook works the first time, but the second run fails with ‘useradd: user already exists’. They added `ignore_errors: true` and now it ‘works’. Here are the two tasks. What's wrong, and how would you rewrite them?”

```yaml
- name: Add deploy user
  ansible.builtin.shell: useradd -m deploy
- name: Set app setting
  ansible.builtin.shell: echo "max_conn=100" >> /etc/app.conf
```

**ID:** F-041 · **Band:** Foundations · **Technology:** Ansible · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **Idempotent means running it again changes nothing.** The result of one run and of many runs is the same. Re-runs are how Ansible keeps servers correct, so every task must survive them.
- **`shell` and `command` describe actions, not states.** Ansible can't tell whether they changed anything, so they always report `changed`. Run twice, they repeat the action: a second `useradd` fails and a second `>>` appends a duplicate line.
- **`ignore_errors` hides the symptom.** The playbook stops failing, but keeps reporting changes and duplicating the line.
- **The fix is a module that describes the desired state:** `ansible.builtin.user` for users, and `lineinfile` with a `regexp` for one setting (or `template` for a whole file).
- **When you must run a command:** use `creates`/`removes`, `changed_when` and `failed_when`, so the task reports the truth. Prefer `command` over `shell` unless you need shell features.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Both tasks describe an action, not a result. Ansible runs playbooks again and again, so every task should be idempotent: run it twice, and the second time nothing changes.

`useradd` fails the second time because the user exists. `ignore_errors` just hides that. Worse, the second task appends `max_conn=100` again on every run, so the file grows duplicate lines. And both tasks report 'changed' every time, so the recap is meaningless and any handler tied to them would fire on every run.

I'd use modules that describe the state I want. `ansible.builtin.user` with `name: deploy` creates the user if it's missing and does nothing if it's there. For the setting, `lineinfile` with a `regexp` of `^max_conn=` and `line: max_conn=100`. It replaces an existing `max_conn` line or adds one, but never duplicates it. If the whole file is ours, a `template` is even better.

If there's truly no module, say for unpacking a release, I'd use `command` with `creates:` pointing at a file the command produces, so it's skipped once done. For read-only commands I'd add `changed_when: false`. Then I'd prove it by running the playbook twice: the second run should show `changed=0`.”

</details>

## How it works and why

**Idempotency, by the Ansible glossary:** an operation is idempotent if performing it once gives exactly the same result as performing it repeatedly without any intervening action. Modules such as `user`, `copy`, `lineinfile`, `file` and `template` achieve this by reading the current state first and acting only if it differs from what you asked for. They report `ok` when nothing needed doing and `changed` when they acted.

**Why `shell` and `command` can't do that.** They run whatever you give them, and Ansible has no idea what that program does. So by default they report `changed` on every run, whatever happened. The `shell` module's own documentation says that for executing a command securely and predictably, it may be better to use `ansible.builtin.command`. Best practice is to use `command` unless `shell` is explicitly required, because `shell` adds shell parsing (pipes, redirects, variables, globbing), and with it quoting and injection risks.

**Tools for commands that must stay:**

| Need | Use |
| --- | --- |
| Run once, skip if the result exists | `creates: /path/it/makes` (or `removes:` for the reverse) |
| A read-only check that must never count as a change | `changed_when: false` |
| Report a change only when output says so | `register:` the result, then `changed_when: "'updated' in result.stdout"` |
| Treat some non-zero exit codes as success | `failed_when: result.rc not in [0, 2]` |

`changed_when` matters beyond the recap: it decides whether a handler is notified. A command that always reports `changed` restarts its service on every run.

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1 against Debian containers).

**The teammate's version, run twice on web1:**

```text
run 1:  web1 : ok=2  changed=2  failed=0
run 2:  fatal: [web1]: FAILED! … "stderr": "useradd: user 'deploy' already exists"
        web1 : ok=0  changed=0  failed=1
```

**With `ignore_errors: true` added to the first task, run twice more:**

```text
web1 : ok=2  changed=2  failed=0  ignored=1
web1 : ok=2  changed=2  failed=0  ignored=1

$ cat /etc/app.conf
max_conn=100
max_conn=100
max_conn=100
```

It "works", but every run claims to change things and the config file grows by one line each time.

**The module version, on web2:**

```yaml
- name: Configure app host with modules
  hosts: web2
  become: true
  gather_facts: false
  tasks:
    - name: Deploy user exists
      ansible.builtin.user:
        name: deploy
        create_home: true
    - name: App setting is present exactly once
      ansible.builtin.lineinfile:
        path: /etc/app.conf
        regexp: '^max_conn='
        line: max_conn=100
        create: true
    - name: Unpack a release only if not already there
      ansible.builtin.command: tar -C /opt -xf /tmp/release.tar
      args:
        creates: /opt/release/VERSION
    - name: Read the config (never a change)
      ansible.builtin.command: cat /etc/app.conf
      register: conf
      changed_when: false
```

```text
run 1:  changed, changed, changed, ok     web2 : ok=4  changed=3  failed=0
run 2:  ok, ok, ok, ok                    web2 : ok=4  changed=0  failed=0

$ cat /etc/app.conf
max_conn=100
```

The second run's `changed=0` is the test of idempotence. Make it part of your routine: run every new playbook twice before you trust it.

## What changes if…

**Follow-up:** “Someone later edits `/etc/app.conf` by hand to `max_conn=500`. What does each version of the playbook do on the next run?”

<details>
<summary>Answer</summary>

- **The `shell` version** appends another `max_conn=100`. The file now has `max_conn=500` *and* `max_conn=100`, and which one wins depends on how the app reads the file, often the first or the last. The recap says `changed`, as always, so nobody notices.
- **The `lineinfile` version** finds the line matching `^max_conn=` and replaces it with `max_conn=100`. It reports `changed` once, which is a real, visible signal that someone changed the server by hand. In the lab, with `--diff`:

  ```text
  -max_conn=500
  +max_conn=100
  web2 : ok=4  changed=1  failed=0
  ```

  Run it with `--check --diff` first (see F-042) to see the drift without fixing it.

**Common mistake:** using `lineinfile` *without* `regexp` for a key=value setting. Then it only checks for the exact line. When the value changes from 100 to 200, it adds a second line instead of replacing the first. In the lab, the file ended up with `max_conn=100` and `max_conn=200`. Use `regexp` to match the key, or manage the whole file with `template`.

</details>

## Practice and references

**Exercise:** Rewrite these tasks so that a second run reports `changed=0`, and say which module or keyword you used for each:
1. `shell: mkdir -p /srv/app && chown deploy /srv/app`
2. `shell: systemctl restart nginx` (it should only restart when the nginx config changes)
3. `command: /opt/app/bin/migrate --check` (read-only; exit code 0 means up to date)

<details>
<summary>Answer key</summary>

1. `ansible.builtin.file` with `path: /srv/app`, `state: directory` and `owner: deploy`. It creates or fixes the directory and reports `ok` once correct.
2. Remove it as a task. Put `notify: Restart nginx` on the task that changes the config (for example `template`), and add a handler using `ansible.builtin.service` (or `ansible.builtin.systemd`) with `name: nginx` and `state: restarted`. The restart then happens only when the config actually changed (handlers: see P-040).
3. Keep `command`, but add `changed_when: false`, because it never changes anything. If exit code 1 means "migrations pending" rather than an error, add `register: m` and `failed_when: m.rc not in [0, 1]`, and use `m.rc == 1` in a later `when:` to run the migration.

Check: run the playbook twice. The second recap must show `changed=0`.

</details>

**References**

- Official: [ansible.builtin.command module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/command_module.html) — Reading goal: learn `creates`, `removes`, and why `command` doesn't use a shell.
- Official: [ansible.builtin.shell module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/shell_module.html) — Reading goal: read the note on when to prefer `command`.
- Official: [Error handling in playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_error_handling.html) — Reading goal: use `changed_when`, `failed_when` and `ignore_errors` correctly.
- Official: [ansible.builtin.lineinfile module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/lineinfile_module.html) — Reading goal: see how `regexp` and `line` replace instead of duplicating.
- Study: [Ansible glossary: Idempotency](https://docs.ansible.com/projects/ansible/latest/reference_appendices/glossary.html) — Reading goal: learn the exact definition you can quote in an interview.

**Related:** [F-040 inventory, ad-hoc and playbooks](F-040-ansible-inventory-ad-hoc-versus-playbook.md) · [F-021 run an app as a systemd service](F-021-run-an-app-as-a-systemd-service.md)
