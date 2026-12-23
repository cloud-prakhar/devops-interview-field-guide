# P-040 · Ansible roles, handlers and variable precedence: why didn't my value apply?

> “We moved our app's configuration into an Ansible role. Now two things puzzle the team: a host-specific `max_conn` in `host_vars` is ignored on every server, and last week a config change went out but the app was never reloaded. Walk me through how roles, variables and handlers work, and what probably went wrong in each case.”

**ID:** P-040 · **Band:** Practitioner · **Technology:** Ansible · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **Role layout:** `tasks/`, `handlers/`, `templates/`, `defaults/` and `vars/`. **`defaults/` is for values meant to be overridden. `vars/` is for values that shouldn't be.**
- **Precedence, roughly:** role defaults < inventory group_vars < host_vars < play vars < role `vars/` < `set_fact` and registered results < extra vars (`-e`), which always win. A value in a role's `vars/main.yml` overrides inventory. That's the likely cause of the ignored host value.
- **Handlers:**
  - they run once at the end of the play (or at `meta: flush_handlers`), however many tasks notified them;
  - they run only if a notifying task reported `changed`;
  - if a later task fails, notified handlers don't run on that host;
  - the next run sees no change and doesn't notify again, so the reload is lost for good.
- **Fixes:**
  - move tunable values to `defaults/`;
  - use `--force-handlers` or `force_handlers: true` where a lost reload is dangerous;
  - flush handlers before smoke tests;
  - design reloads that can be triggered on purpose.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A role is a standard folder structure. Tasks go in `tasks/main.yml`, handlers in `handlers/`, templates in `templates/`. Variables live in two places: `defaults/main.yml` for values users are expected to override, and `vars/main.yml` for values the role wants to fix.

On the ignored `max_conn`: Ansible has a long precedence order. Role defaults are near the bottom, so inventory group_vars and host_vars beat them. But role `vars/` sits *above* inventory. If someone put `max_conn` in the role's `vars/main.yml`, it overrides every host_vars and group_vars value, and only extra vars on the command line beat it. That matches 'ignored on every server'. The fix is to move it to `defaults/`.

On the missing reload: handlers only run when a notifying task reports `changed`, and only at the end of the play. If a task *after* the config change failed on that host, the play stopped there and the handler never ran. The next run finds the file already correct, reports `ok`, doesn't notify, and the reload is lost for good. You end up with a new config on disk and the old one in memory.

Options: run with `--force-handlers` or set `force_handlers: true` on the play, so notified handlers still run when a later task fails. Or put `meta: flush_handlers` before smoke tests, so the reload happens before anything that might fail. And for critical services, make the reload easy to trigger on purpose, for example a tagged task, so recovery is one command.”

</details>

## How it works and why

**Role directories.** The roles documentation describes:
- `tasks/main.yml`: the tasks the role provides;
- `handlers/main.yml`: handlers imported into the parent play;
- `defaults/main.yml`: very low precedence values;
- `vars/main.yml`: higher precedence values for the role;
- `templates/` and `files/`: content for the `template` and `copy` modules.

The variables guide puts it plainly: variables in `defaults` are easily overridden, while explicit includes such as a role's `vars` directory override inventory variables.

**Variable precedence (least to greatest, abridged from the docs):**
1. Role defaults
2. Inventory group vars (`all` first, then specific groups)
3. Inventory host vars
4. Host facts
5. Play `vars`, `vars_files`
6. Role vars (`vars/main.yml`)
7. Block vars, task vars
8. `include_vars`
9. `set_fact`, registered vars
10. Role and include params
11. Extra vars (`-e`), which always win

Two habits keep this manageable:
- define each variable in as few places as possible;
- use `defaults/` for anything a consumer of the role might change.

**Handlers.** A handler is a task that runs only when notified by a task that reported `changed`:
- **Once per play.** Notifying the same handler many times runs it once. Handlers run in the order they're defined, not the order notified.
- **At the end of the play**, or when a `meta: flush_handlers` task is reached.
- **Not after a failure.** If a later task fails on a host, the docs warn that the configuration file might be changed but the service won't be restarted. `--force-handlers`, `force_handlers: true` on the play, or `force_handlers = True` in `ansible.cfg` make Ansible run notified handlers even on hosts with failed tasks.

The diagram shows the lost-reload sequence and where `force_handlers` changes it.

```mermaid
sequenceDiagram
  participant P as ansible-playbook
  participant H as web1
  rect rgb(219, 234, 254)
    P->>H: template app.conf (changed)
    Note over P: notify "Reload app" (queued)
    P->>H: copy logging.conf (changed)
    Note over P: notify again (still one queued)
    P->>H: smoke test
    H-->>P: FAILED
  end
  alt default behaviour
    rect rgb(254, 226, 226)
      Note over P,H: play stops for web1, queued handler dropped
      P->>H: next run: template (ok, no change)
      Note over P,H: nothing notified, reload never happens
    end
  else force_handlers: true
    rect rgb(220, 252, 231)
      P->>H: run "Reload app" (changed)
    end
  end
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1, Debian containers). The role `app` has `defaults/main.yml` with `max_conn: 100` and `log_level: info`. Two tasks (`template` for `/etc/app.conf`, `copy` for a logging file) both notify the handler `Reload app`, which appends a timestamp to `/tmp/app-reloads.log`. The inventory has `group_vars/web.yml` (`max_conn: 200`) and `host_vars/web1.yml` (`max_conn: 300`).

**1. Normal precedence:**

```text
web1  "max_conn=300 log_level=warn"     host_vars beats group_vars beats role defaults; -e log_level=warn wins
web2  "max_conn=200 log_level=warn"
reload log on web1:  reloaded 08:07:15.930502998      (two notifies, one handler run)
with -e max_conn=999 on web1:  "max_conn=999 …"
```

**2. Someone adds `max_conn: 50` to the role's `vars/main.yml`:**

```text
web1  "max_conn=50 log_level=warn"      host_vars 300 ignored
web2  "max_conn=50 log_level=warn"      group_vars 200 ignored
with -e max_conn=999:  "max_conn=999"   only extra vars beat role vars
```

That's the "host_vars ignored on every server" symptom.

**3. The lost reload.** A smoke-test task after the config tasks fails:

```text
run with failure:      changed: [web1]  changed: [web1]  fatal: [web1]: FAILED! …
                       web1 : ok=3  changed=2  failed=1           (no RUNNING HANDLER line)
re-run, test passes:   web1 : ok=3  changed=0  failed=0  skipped=1
reload log on web1:    No such file or directory          the app never reloaded
```

**4. The same failure with `--force-handlers`:**

```text
changed: [web1]  changed: [web1]  fatal: [web1]: FAILED! …
RUNNING HANDLER [app : Reload app]   changed: [web1]
web1 : ok=4  changed=3  failed=1
reload log:  reloaded 08:07:46.224441621
```

The run still fails, which is right, because the smoke test failed. But the server is no longer running stale config without anyone knowing.

## What changes if…

**Follow-up:** “The smoke test should check the *new* config. With handlers at the end of the play, the test runs before the reload. How do you order it?”

<details>
<summary>Answer</summary>

Flush the handlers before the test:

```yaml
- name: Render app config
  ansible.builtin.template: {src: app.conf.j2, dest: /etc/app.conf}
  notify: Reload app
- name: Apply pending reloads now
  ansible.builtin.meta: flush_handlers
- name: Smoke test against the reloaded app
  ansible.builtin.uri: {url: "http://localhost:8080/health", status_code: 200}
```

`meta: flush_handlers` runs every handler notified so far, at that point in the play. The smoke test then checks what's actually running. If the test fails, the reload has already happened, so the failure is real and visible, not hidden behind a stale process. Combine it with `serial` (P-041), so a bad config only reaches one batch of hosts.

**Common mistake:** "fixing" the ignored variable by passing `-e max_conn=…` in the CI job. It works, because extra vars always win. But now nobody can override it per host or group, and the real cause, a value in `vars/` that should be in `defaults/`, stays hidden.

</details>

## Practice and references

**Exercise:** A role sets `http_port: 80` in `defaults/main.yml`. The inventory sets `http_port: 8080` in `group_vars/web.yml`. The play has `vars: {http_port: 8000}`. What value does a web host get? What if the role also had `http_port: 9000` in `vars/main.yml`? And with `-e http_port=7000`?

<details>
<summary>Answer key</summary>

- **Defaults 80, group_vars 8080, play vars 8000 → 8000.** Play vars beat inventory group vars, which beat role defaults.
- **Add role `vars/main.yml` 9000 → 9000.** Role vars sit above play vars in the precedence list.
- **Add `-e http_port=7000` → 7000.** Extra vars always win.

Check with a `debug` task printing `http_port` against one host (`--limit web1`). It's a safe, read-only run. If a value surprises you, search the repository for every place the variable is defined. More than two places is usually a design problem.

</details>

**References**

- Official: [Using variables: variable precedence](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_variables.html) — Reading goal: learn the full precedence list and the advice on where to define variables.
- Official: [Roles](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_reuse_roles.html) — Reading goal: learn the role directory structure, and the difference between `defaults/` and `vars/`.
- Official: [Handlers: running operations on change](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_handlers.html) — Reading goal: see when handlers run, de-duplication and `meta: flush_handlers`.
- Study: [Error handling in playbooks: handlers and failure](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_error_handling.html) — Reading goal: understand why a failed task drops handlers, and the `force_handlers` options.

**Related:** [F-041 idempotence: shell versus modules](../01-foundations/F-041-ansible-idempotence-shell-versus-module.md) · [F-042 preview with --check and --diff](../01-foundations/F-042-ansible-check-diff-limit-preview.md)
