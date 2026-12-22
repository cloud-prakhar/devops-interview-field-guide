# F-020 · Disk full, but `du` can't find the files

> “An alert says the root filesystem on a server is 98% full. You delete a 20 GB log file, but `df` still shows 98%. And `du` adds up to far less than `df` reports. What's going on, and how do you fix it safely?”

**ID:** F-020 · **Band:** Foundations · **Technology:** Linux · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Performance · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You know that **deleting a file only removes its name**. If a process still has it open, the data stays on disk until the process closes it.
- You can explain why **`df` and `du` disagree**: `df` asks the filesystem how many blocks are used, while `du` adds up the files it can find by name.
- You can **find the holder** with `lsof +L1` or by looking for `(deleted)` in `/proc/<pid>/fd`.
- You choose a **safe fix**: restart or signal the process so it reopens its log, or truncate the open file. You don't just kill things at random.
- You prevent a repeat: **log rotation that the application understands**, size limits, and an alert with time to act.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“When `df` and `du` disagree after a delete, the usual cause is a file that was deleted while a process still had it open. On Linux, `rm` removes the directory entry, but the file's data stays until the last open file descriptor is closed. `du` walks names, so it doesn't see it. `df` counts used blocks, so it still does.

To find it I'd run `sudo lsof +L1`, which lists open files whose link count is zero, meaning they've been unlinked. If `lsof` isn't installed, `ls -l /proc/*/fd` and looking for `(deleted)` shows the same thing, with the PID and file descriptor number.

To free the space there are two options. The clean one is to make the process close the file: restart the service in a controlled way, or send the signal it uses to reopen logs, often SIGHUP. If I can't restart it right now, I can truncate the file through `/proc/<pid>/fd/<n>`, which frees the blocks immediately. I'd only do that for a log file, never for a database file.

Then I'd fix the cause. Usually log rotation deleted or renamed the file without telling the application. Use `postrotate` to signal it, or `copytruncate` if the app can't reopen files. Also cap the journal's size and alert at a level that leaves time to act.”

</details>

## How it works and why

**Names and inodes.** A Linux file has an **inode** that holds its data and metadata, and one or more **names** (links) in directories that point at it. `rm` calls `unlink()`. The `unlink(2)` page says that if that was the last name “but any processes still have the file open, the file will remain in existence until the last file descriptor referring to it is closed”.

**Why `df` and `du` disagree.**
- `df` reports what the filesystem says is allocated, including deleted-but-open files.
- `du` walks the directory tree and adds up the files it finds by name. A deleted file has no name, so it's invisible to `du`.

A large gap between them is the signal to look for deleted-but-open files. (Smaller gaps can also come from files hidden under a mount point, or from reserved blocks, so confirm before acting.)

**Finding the holder.** Each process has a `/proc/<pid>/fd` directory with one symbolic link per open file descriptor. For a deleted file the link target ends in `(deleted)`. `lsof +L1` lists exactly these: the `lsof(8)` page says `+L1` “will select open files that have been unlinked”.

**Freeing the space, in order of preference.**
1. **Make the program reopen its log.** Many daemons reopen log files on SIGHUP, or you restart the service during a quiet moment. The old descriptor closes and the kernel frees the blocks.
2. **Truncate through `/proc`.** `: > /proc/<pid>/fd/<n>` sets the file's size to zero, so the space is freed without stopping the process. The process keeps writing to the same, now small, file. Only do this for append-only logs.
3. **Kill the process** if it's not important and nothing else works.

**Why it happens.** A typical cause is a log rotation that renames or deletes the log but never tells the application, so the application keeps writing to the old, deleted file. `logrotate` has two fixes:
- `postrotate` runs a command, such as sending SIGHUP, after rotating;
- `copytruncate` copies the log and then truncates the original in place, for programs that can't reopen their files. It can lose a few lines written between the copy and the truncate.

The diagram shows the investigation. Blue is a check, red is the cause, green is the fix.

```mermaid
flowchart TD
  A["Alert: / at 98%"] -->|"df -h and du -xsh /"| B{"Big gap between df and du?"}
  B -->|"No"| C["Find large files and directories<br/>du -xh / | sort -h | tail"]
  B -->|"Yes"| D["lsof +L1<br/>or /proc/*/fd with (deleted)"]
  D -->|"PID and fd number found"| E["Cause: deleted log still open"]
  E -->|"Preferred"| F["SIGHUP or controlled restart"]
  E -->|"Cannot restart now"| G["Truncate via /proc/PID/fd/N"]
  F -->|"Then"| H["Fix rotation: postrotate or copytruncate,<br/>journal size limits, earlier alert"]
  G -->|"Then"| H
  classDef chk fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,B,C,D chk
  class E bad
  class F,G,H ok
```

## Worked example

Real output from a local reproduction in an Alpine Linux container with a 20 MB `tmpfs` at `/data`. A background shell opens `/data/app.log` as descriptor 3, writes 15 MB to it, and stays running:

```text
--- before delete
tmpfs                    20.0M     15.0M      5.0M  75% /data
15.0M	/data
--- after rm /data/app.log
tmpfs                    20.0M     15.0M      5.0M  75% /data     # df: still used
0	/data                                                         # du: nothing there
--- find the holder
/proc/7/fd/3 -> /data/app.log (deleted)
--- truncate through /proc/7/fd/3
tmpfs                    20.0M         0     20.0M   0% /data     # space is back
```

On a normal server you'd use `lsof` (illustrative output):

```text
$ sudo lsof +L1
COMMAND   PID USER  FD  TYPE DEVICE    SIZE/OFF NLINK    NODE NAME
java     2314 app   7w  REG  259,1  21474836480     0  393218 /var/log/app/app.log (deleted)
```

That says process 2314 still writes about 20 GB to a deleted file on descriptor 7. After checking that the service supports it, `sudo systemctl reload app` or a controlled restart frees the space.

A `logrotate` stanza that tells the application to reopen its log (the reload command is an example):

```text
/var/log/app/*.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    postrotate
        systemctl reload app.service
    endscript
}
```

## What changes if…

**Follow-up:** “`df -h` shows plenty of free space, but writes fail with ‘No space left on device’. What else could be full?”

<details>
<summary>Answer</summary>

Inodes. Every file needs an inode, and a filesystem with millions of tiny files (session files, cache entries, mail queues) can run out of inodes while blocks are still free. `df -i` shows inode use. Find the directory with the most files, for example by counting entries with `find /var -xdev -type f | cut -d/ -f2-4 | sort | uniq -c | sort -n | tail`, then clean up and fix whatever creates them. Other causes worth checking are a different mount (the write might go to `/tmp` or a container's writable layer, not `/`) and a full quota for that user.

**Common mistake:** deleting files under `/var/log` or a database directory by hand while the services are running. The space doesn't come back if the files are still open, and deleting a database's files can corrupt it.

</details>

## Practice and references

**Exercise:** Using Docker on your own machine, run `docker run --rm -it --tmpfs /data:rw,size=20m alpine:3.20 sh`. Inside it, hold a file open from a background process, write data to it, delete it, and show that `df` and `du` disagree. Then find the descriptor in `/proc` and free the space without killing the process.

<details>
<summary>Answer key</summary>

One way: `sh -c 'exec 3>/data/app.log; dd if=/dev/zero bs=1M count=15 >&3; sleep 600' &`, then `rm /data/app.log`. `df -h /data` still shows about 15 MB used while `du -sh /data` shows 0. `ls -l /proc/*/fd 2>/dev/null | grep deleted` shows the descriptor (for example `3 -> /data/app.log (deleted)`), and `: > /proc/<pid>/fd/3` frees it; `df` drops to 0. Exit the shell and the container is removed because of `--rm`. Nothing runs in the cloud.

</details>

**References**

- Official: [unlink(2) — Linux manual page](https://man7.org/linux/man-pages/man2/unlink.2.html) — Reading goal: confirm that an open file stays on disk after its last name is removed.
- Official: [proc_pid_fd(5) — Linux manual page](https://man7.org/linux/man-pages/man5/proc_pid_fd.5.html) — Reading goal: understand the per-process file descriptor links in `/proc`.
- Official: [lsof(8) — Linux manual page](https://man7.org/linux/man-pages/man8/lsof.8.html) — Reading goal: use `+L1` to list unlinked open files.
- Official: [logrotate(8) — Linux manual page](https://man7.org/linux/man-pages/man8/logrotate.8.html) — Reading goal: compare `postrotate` with `copytruncate`.
- Official: [journald.conf](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html) — Reading goal: cap the journal with `SystemMaxUse=` and `SystemKeepFree=`.
- Study: [GNU Coreutils: df invocation](https://www.gnu.org/software/coreutils/manual/html_node/df-invocation.html) — Reading goal: see what `df` reports, including the `-i` inode view.

**Related:** [F-010 actionable CloudWatch alarms](F-010-actionable-cloudwatch-alarms.md) · [F-019 SIGTERM versus SIGKILL](F-019-sigterm-versus-sigkill.md)
