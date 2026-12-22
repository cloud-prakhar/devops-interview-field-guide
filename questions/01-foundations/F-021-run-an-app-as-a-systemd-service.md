# F-021 · Run an app as a systemd service and read its logs

> “A small API currently runs on a server inside a `screen` session. Turn it into a proper service: it should start at boot, restart if it crashes, and you should be able to read its logs. Walk me through the unit file and the commands.”

**ID:** F-021 · **Band:** Foundations · **Technology:** Linux · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You write a **unit file** in `/etc/systemd/system/` with `[Unit]`, `[Service]` and `[Install]` sections, and know what each one is for.
- You run the service as a **dedicated non-root user**, with a restart policy (`Restart=on-failure`) and a sensible delay.
- You know the command sequence: **`daemon-reload`**, **`enable --now`**, **`status`**, and **`journalctl -u`** with time and priority filters.
- You know about **start rate limiting**: a crash loop stops with “Start request repeated too quickly”, and you find the cause in the journal.
- Bonus: simple **hardening** options such as `NoNewPrivileges=` and `ProtectSystem=`.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd create `/etc/systemd/system/hello-api.service`. The `[Unit]` section has a description and ordering, for example `After=network-online.target` if it needs the network at start. The `[Service]` section has `ExecStart=` with the full command, `User=` for a dedicated account so it doesn't run as root, `WorkingDirectory=`, an `EnvironmentFile=` for settings, and `Restart=on-failure` with `RestartSec=5s`. The `[Install]` section has `WantedBy=multi-user.target`, which is what makes `enable` start it at boot.

Then: `systemd-analyze verify` to catch typos, `systemctl daemon-reload` so systemd reads the new file, `systemctl enable --now hello-api` to enable and start it, and `systemctl status hello-api` to see whether it's running, its main PID and the last log lines.

Its standard output and errors go to the journal, so `journalctl -u hello-api -f` follows the logs, `--since '10 min ago'` narrows by time, and `-p err` shows only errors. If it crash-loops, systemd stops trying after five starts in ten seconds by default and the status says ‘Start request repeated too quickly’. I'd read the journal for the real error, fix it, and run `systemctl reset-failed` before starting again. I'd add a few hardening options like `NoNewPrivileges=yes` and `ProtectSystem=strict` as well.”

</details>

## How it works and why

**Units.** systemd manages everything as **units**: services, sockets, timers, mounts and more. Unit files you write go in `/etc/systemd/system/`, which takes priority over the package-provided ones in `/usr/lib/systemd/system/`.

**The three sections.**
- **`[Unit]`**: description and relationships. `After=` only controls **order**. `Wants=` or `Requires=` pull another unit in. They're often used together.
- **`[Service]`**: how to run it.
  - `Type=simple` (the default when `ExecStart=` is set) treats the started process as the service.
  - `User=` drops root privileges.
  - `Restart=on-failure` restarts the service after a non-zero exit, a crash or a timeout.
  - `RestartSec=` sets the pause before a restart (default 100 ms).
- **`[Install]`**: used only by `systemctl enable`. `WantedBy=multi-user.target` creates a link so the service starts with the normal boot target.

**Why `daemon-reload`.** systemd keeps parsed unit files in memory. After creating or editing a unit file, `systemctl daemon-reload` makes it read them again. Without it, you start the old version. This is different from `systemctl reload`, which asks the *application* to reload its own config.

**Start rate limiting.** `StartLimitIntervalSec=` and `StartLimitBurst=` in `[Unit]` stop endless crash loops. The system-wide defaults are 10 seconds and 5 starts. When the limit is hit, the unit goes to `failed` with the message “Start request repeated too quickly”. `systemctl reset-failed` clears it.

**Logs.** A service's standard output and standard error go to the **journal** by default. `journalctl` filters it:
- `-u` by unit;
- `-b` by boot;
- `--since` and `--until` by time;
- `-p` by priority, from 0 “emerg” to 7 “debug”;
- `-f` to follow new entries.

**Hardening.** Options in `systemd.exec(5)` limit what a process can do even if it's compromised:
- `NoNewPrivileges=yes` stops it gaining privileges through setuid programs;
- `ProtectSystem=strict` makes the whole filesystem read-only for the service, except paths you allow with `ReadWritePaths=` or `StateDirectory=`;
- `ProtectHome=yes` hides home directories.

The diagram shows the lifecycle. Blue is your action, green is normal running, red is the failure path.

```mermaid
flowchart LR
  W["Write unit file<br/>/etc/systemd/system/hello-api.service"] -->|"systemd-analyze verify"| R["systemctl daemon-reload"]
  R -->|"enable --now"| A["active (running)<br/>starts at every boot"]
  A -->|"process exits non-zero"| X["Restart after RestartSec"]
  X -->|"back up"| A
  X -->|"more than 5 starts in 10 s"| F["failed: Start request<br/>repeated too quickly"]
  F -->|"journalctl -u, fix, reset-failed"| R
  classDef act fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class W,R act
  class A ok
  class X,F bad
```

## Worked example

The unit file (the paths, user and port are examples):

```ini
[Unit]
Description=Hello API (example)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=helloapi
WorkingDirectory=/opt/hello-api
EnvironmentFile=-/etc/hello-api/env
ExecStart=/usr/bin/python3 -m http.server 8080 --bind 127.0.0.1
Restart=on-failure
RestartSec=5s
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes

[Install]
WantedBy=multi-user.target
```

The `-` in front of the `EnvironmentFile=` path means “ignore it if it doesn't exist”. `systemd-analyze verify ./hello-api.service` checked this file with no errors on systemd 255.

Commands, in order:

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin helloapi
sudo cp hello-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now hello-api
systemctl status hello-api
journalctl -u hello-api --since '10 min ago'
journalctl -u hello-api -p err -b       # errors only, this boot
```

A crash loop, reproduced safely as a temporary user-level service with `systemd-run --user` (real output, host name shortened):

```text
$ systemctl --user status fg-demo
× fg-demo.service - /usr/bin/python3 -c "...sys.exit('config file /etc/demo.conf not found')"
     Active: failed (Result: exit-code) since Tue 2026-12-22 07:59:30 UTC; 2s ago
   Main PID: 43670 (code=exited, status=1/FAILURE)

$ journalctl --user -u fg-demo
... python3[43670]: config file /etc/demo.conf not found
... systemd[671]: fg-demo.service: Main process exited, code=exited, status=1/FAILURE
... systemd[671]: fg-demo.service: Scheduled restart job, restart counter is at 3.
... systemd[671]: fg-demo.service: Start request repeated too quickly.
... systemd[671]: fg-demo.service: Failed with result 'exit-code'.
```

The status shows *that* it failed. The journal shows *why*: a missing config file.

## What changes if…

**Follow-up:** “You edited the unit file to add an environment variable, ran `systemctl restart hello-api`, and the variable still isn't there. Why?”

<details>
<summary>Answer</summary>

systemd is still using the old, cached unit definition. You need `systemctl daemon-reload` before the restart; `systemctl status` even warns that the unit file changed on disk. For changes to a packaged unit, don't edit the file under `/usr/lib/systemd/system/`, because an upgrade overwrites it. Use `systemctl edit hello-api`, which creates a drop-in file in `/etc/systemd/system/hello-api.service.d/` and reloads for you.

**Common mistake:** passing secrets as environment variables (`Environment=` or `EnvironmentFile=`). The `systemd.exec(5)` page warns that a unit's environment variables “are exposed to unprivileged clients via D-Bus IPC” and are inherited by child processes. Use systemd credentials (`LoadCredential=`) instead, which the service reads as files.

</details>

## Practice and references

**Exercise:** On a Linux machine with systemd, run a crashing command as a temporary user service: `systemd-run --user --unit=demo -p Restart=on-failure -p RestartSec=1 sh -c 'echo starting; exit 1'`. Watch it with `systemctl --user status demo` and `journalctl --user -u demo`. Explain the messages, then clean up.

<details>
<summary>Answer key</summary>

The service starts, prints `starting`, exits with status 1, and is restarted every second until the start limit (five starts in ten seconds by default) is reached. The status then shows `failed` and the journal shows “Start request repeated too quickly”. `systemctl --user reset-failed demo` removes the failed transient unit. No root access, file changes or cloud resources are needed. If `journalctl --user` shows nothing, your system may not keep a persistent journal (the `journalctl` page notes `--user` needs it); the last lines in `systemctl --user status demo` still show the messages.

</details>

**References**

- Official: [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html) — Reading goal: learn `Type=`, `ExecStart=`, `Restart=` and `RestartSec=`.
- Official: [systemd.unit](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html) — Reading goal: understand `After=`, `Wants=`, `[Install]` and start rate limiting.
- Official: [systemd-system.conf](https://www.freedesktop.org/software/systemd/man/latest/systemd-system.conf.html) — Reading goal: find the default start limits (10 s, 5 starts).
- Official: [systemctl](https://www.freedesktop.org/software/systemd/man/latest/systemctl.html) — Reading goal: see the difference between `daemon-reload` and `reload`.
- Official: [journalctl](https://www.freedesktop.org/software/systemd/man/latest/journalctl.html) — Reading goal: filter by unit, boot, time and priority.
- Official: [systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) — Reading goal: read `User=`, `NoNewPrivileges=` and `ProtectSystem=`.
- Study: [systemd — ArchWiki](https://wiki.archlinux.org/title/Systemd) — Reading goal: practise writing units and using drop-in files to override packaged units.

**Related:** [F-019 SIGTERM versus SIGKILL](F-019-sigterm-versus-sigkill.md) · [F-020 disk full, but du can't find the files](F-020-disk-full-but-du-disagrees.md)
