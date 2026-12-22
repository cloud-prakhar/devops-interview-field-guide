# P-019 · “Too many open files”

> “An API service starts failing requests with `Too many open files` (`EMFILE`) about a day after each deploy. A restart fixes it for another day. Someone has already raised `nofile` in `/etc/security/limits.conf` and it made no difference. What's going on?”

**ID:** P-019 · **Band:** Practitioner · **Technology:** Linux · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know the error is about **file descriptors**, which include sockets and pipes as well as files. `EMFILE` is the **per-process** limit (`RLIMIT_NOFILE`); `ENFILE` is the **system-wide** limit.
- You check the **real limit of the running process** in `/proc/<pid>/limits`, not the shell's `ulimit`.
- You know **`limits.conf` applies to login sessions through PAM**, not to systemd services; services use `LimitNOFILE=`. The systemd default is a soft limit of 1024 and a hard limit of 524288.
- You see that **failing a day after each restart** suggests a **leak**, and you find what's leaking: count descriptors by type in `/proc/<pid>/fd`, and look for sockets stuck in `CLOSE_WAIT`.
- You fix the leak *and* set a sensible limit, and you **monitor descriptor use against the limit**.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“‘Too many open files’ means the process has hit its file-descriptor limit: `EMFILE`, the per-process `RLIMIT_NOFILE`. Descriptors include network sockets, so for an API it's usually connections.

First, why the change did nothing: `/etc/security/limits.conf` is applied by PAM to login sessions. A systemd service never goes through PAM, so it keeps systemd's limit. That defaults to a soft limit of 1024 and a hard limit of 524288. I'd confirm with `grep 'open files' /proc/<pid>/limits` for the running process.

Second, the pattern: it fails a day after each restart. That's a leak, not a too-low limit. I'd count descriptors over time with `ls /proc/<pid>/fd | wc -l`, and group them by type with `ls -l /proc/<pid>/fd`. If most are sockets, `ss -tanp` shows their state. Lots of `CLOSE_WAIT` means the other side closed the connection and our code never called `close()`, typically an HTTP client response body that's never closed or a connection pool created per request.

The fix is in the code: close responses, reuse one client or pool, set timeouts. Meanwhile I'd raise the soft limit with `LimitNOFILE=` in a drop-in, to buy time between restarts, and add a metric for open descriptors as a percentage of the limit. A higher limit alone just moves the crash further out.”

</details>

## How it works and why

**File descriptors and limits.** Every open file, socket, pipe, `epoll` instance or event file uses a descriptor. The `getrlimit(2)` page says `RLIMIT_NOFILE` is one more than the highest descriptor number a process may open. `open(2)` returns:
- **`EMFILE`** when “the per-process limit on the number of open file descriptors has been reached”;
- **`ENFILE`** when the **system-wide** limit is reached. That limit is shown in `/proc/sys/fs/file-max`, with current use in `/proc/sys/fs/file-nr`.

**Soft and hard limits.** A process can raise its own soft limit up to its hard limit. systemd's documentation says `DefaultLimitNOFILE=` defaults to `1024:524288`. It also explains that the soft limit stays at 1024 because the old `select()` call can't handle descriptors above 1023, and that applications which don't use `select()` should raise their soft limit to the hard limit themselves.

**Where the limit comes from.**

| How the process starts | Limit comes from |
| --- | --- |
| systemd service | `LimitNOFILE=` in the unit, or `DefaultLimitNOFILE=` |
| Login shell (SSH, console) | PAM's `pam_limits` reading `/etc/security/limits.conf` and `limits.d/` |
| Docker container | `--ulimit nofile=…` or the daemon's default |
| Child process | Inherited from its parent |

That's why `ulimit -n` in your SSH session can show 65536 while the service is stuck at 1024. Always read `/proc/<pid>/limits`.

**Leaks show as a climb.** A healthy service's descriptor count goes up and down with load. A leak climbs steadily until it hits the soft limit. Then everything that needs a new descriptor fails: accepting connections, opening log files, even loading a module. `CLOSE_WAIT` is the classic socket leak. The peer has sent its FIN and the kernel is waiting for **our** application to close its end, which it never does.

The diagram shows how the descriptor count behaves with and without a leak. Blue is normal behaviour, red the leak.

```mermaid
flowchart LR
  S["Service starts<br/>about 50 fds"] -->|"requests open and close sockets"| H["Count rises and falls<br/>with load"]
  S -->|"response bodies never closed"| L["Count climbs steadily<br/>sockets in CLOSE_WAIT"]
  L -->|"reaches soft limit 1024"| E["EMFILE: accept, open, connect fail"]
  E -->|"restart"| S
  L -->|"fix: close responses, reuse client"| H
  classDef ok fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class S,H ok
  class L,E bad
```

## Worked example

Real output from a local test: the soft and hard limits set to 64, and Python opening `/dev/null` until it fails.

```text
$ bash -c 'ulimit -n 64; python3 leak.py'
OSError [Errno 24] Too many open files: '/dev/null' after 61 opens
Max open files            64                   64                   files
```

61 opens plus standard input, output and error is 64. In the same run, Python's next `import` also failed with `Errno 24`: once descriptors run out, *unrelated* parts of the program break too, which is why the errors in production look so random.

Diagnosing the service (illustrative output; the PID is an example):

```text
$ systemctl show api.service -p LimitNOFILE -p LimitNOFILESoft
LimitNOFILE=524288
LimitNOFILESoft=1024

$ grep 'open files' /proc/4182/limits
Max open files            1024                 524288               files

$ ls /proc/4182/fd | wc -l
1021

$ ls -l /proc/4182/fd | awk '{print $NF}' | sed 's/:.*//' | sort | uniq -c | sort -n | tail -3
      3 /var/log/api/app.log
     12 anon_inode
   1002 socket

$ ss -tanp state close-wait | grep -c 'pid=4182'
987
```

987 sockets in `CLOSE_WAIT` owned by the service: the remote side closed, our code didn't. The code review finds a payment-provider client that reads the response status but never closes the response body on error paths.

Changes:
1. Fix the client: always close the response, and use one shared client with a bounded connection pool and timeouts.
2. Raise the soft limit while the fix rolls out, with a drop-in from `systemctl edit api.service`:

   ```ini
   [Service]
   LimitNOFILE=65536
   ```

3. Export the open descriptor count (for example the `process_open_fds` and `process_max_fds` metrics many Prometheus client libraries provide), and alert above 80% of the limit.

## What changes if…

**Follow-up:** “After the fix, a different host shows `ENFILE: Too many open files in system`. Is that the same problem?”

<details>
<summary>Answer</summary>

No. `ENFILE` is the **system-wide** limit (`/proc/sys/fs/file-max`), not one process's limit. Compare the first and third numbers in `/proc/sys/fs/file-nr` (allocated versus maximum) to confirm. Then find which processes hold the most descriptors, for example by counting entries in each `/proc/<pid>/fd` as root. On modern kernels `file-max` is usually very large, so hitting it often means a host running many leaking processes, or a deliberately lowered value. Raising `fs.file-max` with `sysctl` is a stopgap; the fix is still to find the leak.

**Common mistake:** “fixing” `EMFILE` by setting very high limits everywhere. It hides leaks until they become memory problems, and the systemd documentation recommends using `MemoryMax=` to control a service's overall memory use, which includes descriptor memory, rather than tight descriptor limits.

</details>

## Practice and references

**Exercise:** On a Linux machine, run a small script that opens sockets or files in a loop under `ulimit -n 64` and catches the error. Then, for a real service on your machine (for example `systemd-journald` or `sshd`), read its `/proc/<pid>/limits`, count its descriptors, and compare the limit with your shell's `ulimit -n`.

<details>
<summary>Answer key</summary>

The script fails with `Errno 24` (`EMFILE`) at about 61 new descriptors, because three are already open for standard input, output and error. For the service, `/proc/<pid>/limits` usually shows the systemd soft limit (often 1024, or a value the unit sets) with a hard limit of 524288, which differs from your login shell's limit set by PAM. The count in `/proc/<pid>/fd` is usually far below the limit for a healthy service. Reading another user's `/proc/<pid>` may need `sudo`. Nothing is changed and nothing runs in the cloud.

</details>

**References**

- Official: [open(2) — Linux manual page](https://man7.org/linux/man-pages/man2/open.2.html) — Reading goal: tell `EMFILE` from `ENFILE`.
- Official: [getrlimit(2) — Linux manual page](https://man7.org/linux/man-pages/man2/getrlimit.2.html) — Reading goal: understand soft and hard `RLIMIT_NOFILE` limits.
- Official: [systemd.exec: process properties](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) — Reading goal: read the `LimitNOFILE=` advice about `select()` and raising the soft limit.
- Official: [systemd-system.conf](https://www.freedesktop.org/software/systemd/man/latest/systemd-system.conf.html) — Reading goal: find the `DefaultLimitNOFILE=1024:524288` default.
- Official: [limits.conf(5) — Linux manual page](https://man7.org/linux/man-pages/man5/limits.conf.5.html) — Reading goal: see that `pam_limits` applies to login sessions.
- Official: [proc_sys_fs(5) — Linux manual page](https://man7.org/linux/man-pages/man5/proc_sys_fs.5.html) — Reading goal: read `file-max` and `file-nr`.
- Official: [Prometheus: writing client libraries (standard process metrics)](https://prometheus.io/docs/instrumenting/writing_clientlibs/) — Reading goal: find `process_open_fds` and `process_max_fds`.
- Study: [ss(8) — Linux manual page](https://man7.org/linux/man-pages/man8/ss.8.html) — Reading goal: filter sockets by state, such as `close-wait`.

**Related:** [F-020 disk full, but du can't find the files](../01-foundations/F-020-disk-full-but-du-disagrees.md) · [F-021 run an app as a systemd service](../01-foundations/F-021-run-an-app-as-a-systemd-service.md)
