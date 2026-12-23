# F-040 · Ansible inventory, ad-hoc commands and playbooks: when do you use which?

> “You've got six Linux servers: four web servers and two database servers. You need to check uptime on the web servers right now, and you also need every web server to have the same login banner from now on. How would you do each with Ansible, and how does Ansible know which servers are which?”

**ID:** F-040 · **Band:** Foundations · **Technology:** Ansible · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **The inventory is the list of managed hosts, organised into groups.** Groups can contain other groups (`children`). Every host is also in the built-in `all` group.
- **Ad-hoc commands are for one-off tasks**, like checking uptime or restarting something once. **Playbooks are for anything you'll do again**: they're files, so they can be reviewed, version-controlled and re-run.
- **Patterns choose the targets.** A group name, `web:!db` to exclude, and `--limit` to narrow a run.
- **`command` versus `shell`.** The default ad-hoc module, `command`, doesn't use a shell, so pipes and redirects don't work. `shell` does, with more risk.
- **Re-running a well-written playbook changes nothing** the second time (`changed=0`). That's how you know the servers match what the file says.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, the inventory. It's a file listing my servers in groups. Here I'd have a `web` group with the four web servers, a `db` group with the two database servers, and maybe a `prod` group whose children are `web` and `db`. Ansible always adds an `all` group containing every host.

For uptime right now, that's a one-off question, so an ad-hoc command is fine: `ansible web -a uptime`. The default module is `command`, which runs the program directly without a shell. If I needed a pipe, I'd have to use the `shell` module, but I'd rather use a proper module if one exists.

The login banner is different. It's something I want to stay true for ever, on every web server, including new ones. So I'd write a short playbook that targets `web`, uses `become` for root, and uses a module like `lineinfile` or `copy` to set the banner. I'd commit it to Git, so it's reviewed and repeatable. Running it a second time should report `changed=0`, which tells me the servers already match.

If I'd done the banner as an ad-hoc command instead, nobody would know it was done, or how. And the next person might do it differently.”

</details>

## How it works and why

**Inventory.** An inventory file (INI or YAML) lists hosts and groups. Even if you define no groups, Ansible creates two: `all`, which contains every host, and `ungrouped`, for hosts that aren't in any other group. So every host belongs to at least two groups. A group can contain other groups through `:children`, which lets you target "all production" without repeating hosts. Variables can be attached to hosts or groups, for example `ansible_python_interpreter` under `[all:vars]`.

**Patterns.** The first argument of `ansible`, and `hosts:` in a playbook, are patterns:

| Pattern | Targets |
| --- | --- |
| `all` | Every host |
| `web` | Hosts in the `web` group |
| `web:db` | Hosts in either group |
| `prod:!db` | Hosts in `prod` except those in `db` |
| `web:&staging` | Hosts in both groups |

`--limit` narrows a run further, for example to one host while you test.

**Ad-hoc commands.** `ansible <pattern> -m <module> -a "<args>"` runs one module once. The Ansible docs say ad-hoc commands are great for tasks you repeat rarely. The default module is `ansible.builtin.command`, which doesn't support shell syntax such as pipes and redirects. For those you need `ansible.builtin.shell`. Like playbooks, ad-hoc tasks with state modules check the current state and only act if it differs.

**Playbooks.** A playbook is a YAML file of plays. Each play maps a pattern to an ordered list of tasks, and each task calls a module. Plays and tasks run from top to bottom. The docs' advice: if you need to run a task more than once, write a playbook and put it under source control. You can then use it both to push changes and to confirm that servers still match.

The diagram shows how the pieces connect.

```mermaid
flowchart LR
  INV["inventory.ini<br/>groups: web, db, prod"] -->|"pattern selects hosts"| CTL["control node<br/>(ansible / ansible-playbook)"]
  ADHOC["ad-hoc: ansible web -a uptime<br/>one module, once"] --> CTL
  PB["playbook motd.yml<br/>in Git, reviewed"] -->|"plays, tasks in order"| CTL
  CTL -->|"SSH, runs module"| W["web1..web4"]
  CTL -.->|"not targeted"| D["db1, db2"]
  W -->|"ok / changed per task"| RECAP["PLAY RECAP:<br/>changed=0 on re-run"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef run fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef idle fill:#f3f4f6,stroke:#6b7280,color:#374151
  classDef once fill:#fef3c7,stroke:#d97706,color:#78350f
  class INV,PB src
  class CTL,W,RECAP run
  class D idle
  class ADHOC once
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1 on a control container; six Debian containers with SSH as managed hosts).

**Inventory** (`inventory.ini`):

```ini
[web]
web1
web2
web3
web4

[db]
db1
db2

[prod:children]
web
db

[all:vars]
ansible_python_interpreter=/usr/local/bin/python3.12
```

The last line pins the Python interpreter on the hosts. Without it, Ansible 2.22 discovered the interpreter on its own and warned that a future Python install could change which one it picks.

```text
$ ansible-inventory --graph
@all:
  |--@ungrouped:
  |--@prod:
  |  |--@web:
  |  |  |--web1 … web4
  |  |--@db:
  |  |  |--db1
  |  |  |--db2

$ ansible 'prod:!db' --list-hosts
  hosts (4):
    web1
    web2
    web3
    web4
```

**`command` versus `shell`:**

```text
$ ansible web1 -a "echo hi | wc -c"
web1 | CHANGED | rc=0 >>
hi | wc -c

$ ansible web1 -m ansible.builtin.shell -a "echo hi | wc -c"
web1 | CHANGED | rc=0 >>
3
```

With `command`, the pipe was passed to `echo` as text. Only `shell` ran it as a pipeline. Both report `CHANGED`, because Ansible can't know whether an arbitrary command changed anything.

**The banner: ad-hoc first, then as a playbook.** An ad-hoc `lineinfile` added "Managed by Ansible" to `/etc/motd` (`CHANGED`, then `SUCCESS` on a second run). Then this playbook was written:

```yaml
- name: Standard login banner on web servers
  hosts: web
  become: true
  tasks:
    - name: Banner line is present
      ansible.builtin.lineinfile:
        path: /etc/motd
        line: "Managed by Ansible - changes here will be overwritten"
        create: true
    - name: Support contact file
      ansible.builtin.copy:
        dest: /etc/support-contact
        content: "on-call: platform-team\n"
        mode: "0644"
```

```text
run 1:  web1 : ok=3  changed=2  unreachable=0  failed=0 …   (same for web2–web4)
run 2:  web1 : ok=3  changed=0  unreachable=0  failed=0 …
```

`ok=3` counts the two tasks plus fact gathering. The second run's `changed=0` shows the servers match the file.

The ad-hoc change left a trace, though. `/etc/motd` now ends with *both* lines:

```text
Managed by Ansible
Managed by Ansible - changes here will be overwritten
```

`lineinfile` makes sure *its* line is present. It doesn't remove lines it doesn't know about. The one-off command created drift that no file records. That's the practical reason to put lasting changes in a playbook from the start.

## What changes if…

**Follow-up:** “Ad-hoc commands also check state and can be idempotent. So why not just keep a text file of ad-hoc commands and run them when needed?”

<details>
<summary>Answer</summary>

Because a playbook gives you things a list of commands doesn't:
- **Order and dependencies:** tasks run in sequence, and later tasks can use earlier results through `register`, handlers and conditions.
- **Review and history:** a playbook in Git has pull requests, diffs and blame. A notes file of commands is easy to copy wrongly, and nothing tells you which ones were actually run.
- **Repeatable targeting:** `hosts: web` with privilege escalation (`become`) set once, instead of retyping patterns and flags.
- **Checking without changing:** `ansible-playbook --check --diff` shows what *would* change across the whole set of tasks (see F-042).
- **Re-use:** variables, templates and roles (see P-040).

**Common mistake:** fixing production by ad-hoc command during an incident and never writing it back into the playbook. The next playbook run either undoes the fix or, as in the lab, leaves a mix of old and new settings that nobody can explain.

</details>

## Practice and references

**Exercise:** Write an inventory with groups `web` (web1, web2), `db` (db1) and `staging` (web2, db1). What do these patterns target: `web:&staging`, `all:!staging`, `web:db`? Then write the ad-hoc command that shows free disk space on every staging host, and say whether you'd use `command` or `shell` for `df -h / | tail -1`.

<details>
<summary>Answer key</summary>

- `web:&staging` → web2 (in both groups).
- `all:!staging` → web1 (every host except web2 and db1).
- `web:db` → web1, web2, db1.
- Free disk space on staging: `ansible staging -a "df -h /"`. That uses the default `command` module, which is enough because there's no shell syntax.
- `df -h / | tail -1` contains a pipe, so it needs `-m ansible.builtin.shell`. With `command`, the `|`, `tail` and `-1` are passed to `df` as arguments. In the lab that failed with `df: invalid option -- '1'` and `rc=1`. Better still, use `df -h /` and read the last line yourself, or use `ansible.builtin.setup` facts (`ansible_mounts`) for structured data.
- Check your patterns with `ansible '<pattern>' --list-hosts` before running anything. It contacts no hosts.

</details>

**References**

- Official: [How to build your inventory](https://docs.ansible.com/projects/ansible/latest/inventory_guide/intro_inventory.html) — Reading goal: learn groups, `children`, the default `all` and `ungrouped` groups, and group variables.
- Official: [Introduction to ad hoc commands](https://docs.ansible.com/projects/ansible/latest/command_guide/intro_adhoc.html) — Reading goal: see when ad-hoc commands fit, and the difference between the `command` and `shell` modules.
- Official: [Ansible playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_intro.html) — Reading goal: understand plays, tasks and execution order, and why playbooks belong in source control.
- Study: [Patterns: targeting hosts and groups](https://docs.ansible.com/projects/ansible/latest/inventory_guide/intro_patterns.html) — Reading goal: practise union, exclusion, intersection and `--limit`.

**Related:** [F-021 run an app as a systemd service](F-021-run-an-app-as-a-systemd-service.md) · [F-028 read a Terraform plan](F-028-read-a-terraform-plan-update-versus-replace.md)
