# F-018 · “Permission denied” when running the deploy script

> “On a new Linux server you run `./deploy.sh` and get `Permission denied`. Your colleague says ‘just use sudo’. What do you check instead, and what are the possible causes?”

**ID:** F-018 · **Band:** Foundations · **Technology:** Linux · **Style:** Incident · **Roles:** DevOps, SRE · **Domains:** Security, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You don't reach for `sudo`: running as root doesn't fix a missing execute bit or a `noexec` mount, and it hides the real problem.
- You check the **execute permission** with `ls -l` and know that a script needs `x` for the user running it, and that Git stores an executable bit too.
- You know the other causes that look similar:
  - the filesystem is mounted **`noexec`**;
  - a **directory** in the path isn't searchable;
  - the script's **interpreter line** is wrong (for example Windows line endings), which gives a different error.
- You read the **exit code and the exact message**: 126 means found but not executable; 127 means a command or interpreter wasn't found.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd look, not escalate. `ls -l deploy.sh` shows the mode. If there's no `x`, the file simply isn't executable. That's common when a script is created on the server or copied without its mode. The fix is `chmod +x deploy.sh`, or `chmod u+x` if only the owner should run it. If it comes from Git, I'd also fix the mode in the repository with `git update-index --chmod=+x`, so the next checkout is right.

If the mode already has `x`, I'd check where it lives. If the filesystem is mounted `noexec`, which some servers do for `/tmp` or for shared mounts, the kernel refuses to execute anything there, even as root. `findmnt -T .` shows the mount options. The fix is to run it from a normal location, not to remount.

Two related errors: if a directory in the path isn't searchable, you get the same message, so `namei -l` on the full path shows every component's permissions. And if the first line has Windows line endings, bash looks for an interpreter literally called `bash` followed by a carriage return, and reports it can't find it. That's exit code 127, not 126, and the fix is converting the line endings.

Sudo would at best mask the problem and at worst run a deploy as root that should never run as root.”

</details>

## How it works and why

**What happens when you run `./deploy.sh`.** The shell asks the kernel to execute the file with `execve()`. The kernel checks:
1. **Search permission** on every directory in the path.
2. **Execute permission** on the file for the calling user.
3. That the filesystem isn't mounted **`noexec`**.

The `execve(2)` manual page lists all three as reasons for `EACCES` (permission denied). If the file starts with `#!`, the kernel then runs the named interpreter with the script as an argument. If that interpreter doesn't exist, the error is `ENOENT` (not found).

**Exit codes.** Bash returns **126** when a command is found but can't be executed, and **127** when a command (or here, the interpreter) isn't found. Reading the code narrows the cause quickly.

**Why sudo is wrong here.**
- A missing `x` bit stops root too. The `path_resolution(7)` page says root's override “grants execute permission only when at least one of the file's three execute permission bits is set”.
- `noexec` applies to everyone.
- Worse, running a deploy as root changes file ownership and widens the damage of any bug.

**Running with `bash deploy.sh` instead.** This works even without `x` and even on a `noexec` mount, because the kernel executes `/bin/bash`, which then *reads* the script. It's fine for a one-off, but it bypasses the intent of `noexec` and hides a packaging problem, so fix the cause.

**Git and the execute bit.** Git records whether a file is executable (mode `100755` versus `100644`). If a script was committed without it, every clone gets a non-executable file. `git update-index --chmod=+x` changes the recorded mode without touching the content.

The diagram shows the decision path. Blue is the check, red is a cause, green is the fix.

```mermaid
flowchart TD
  E["./deploy.sh: Permission denied<br/>exit code 126"] -->|"ls -l deploy.sh"| X{"Execute bit set?"}
  X -->|"No"| C1["Cause: mode 644"]
  C1 -->|"chmod u+x, and fix the mode in Git"| F1["Runs"]
  X -->|"Yes"| M{"findmnt -T . shows noexec?"}
  M -->|"Yes"| C2["Cause: noexec mount"]
  C2 -->|"Move script to an exec-allowed path"| F1
  M -->|"No"| D["namei -l on full path:<br/>directory without x?"]
  D -->|"Fix directory permission"| F1
  classDef chk fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class E,X,M,D chk
  class C1,C2 bad
  class F1 ok
```

## Worked example

Illustrative output. The messages and exit codes match a local test with bash 5.2 and an Alpine 3.20 container; names, sizes and times are made up.

```text
$ ./deploy.sh
bash: ./deploy.sh: Permission denied
$ echo $?
126
$ ls -l deploy.sh
-rw-r--r-- 1 dev dev 31 Dec 22 09:10 deploy.sh
$ chmod u+x deploy.sh && ./deploy.sh
deployed
```

The `noexec` case, reproduced in a container with a `tmpfs` mounted `noexec`:

```text
$ ls -l /work/d.sh
-rwxr-xr-x 1 root root 18 Dec 22 07:53 /work/d.sh
$ /work/d.sh
sh: /work/d.sh: Permission denied          # exit 126, even as root, even with x set
$ grep /work /proc/mounts
tmpfs /work tmpfs rw,nosuid,nodev,noexec,relatime 0 0
```

Windows line endings give a different message and exit code (bash 5.2 wording; older versions say “bad interpreter”):

```text
$ ./crlf.sh
bash: ./crlf.sh: cannot execute: required file not found
$ echo $?
127
$ head -1 crlf.sh | od -c | head -1
0000000   #   !   /   b   i   n   /   b   a   s   h  \r  \n
```

Fix with `sed -i 's/\r$//' crlf.sh` (or `dos2unix`), and add a `.gitattributes` rule such as `*.sh text eol=lf` so it doesn't come back.

Fix the mode in Git so every checkout is executable:

```bash
git update-index --chmod=+x deploy.sh
git ls-files -s deploy.sh     # now shows 100755
git commit -m "Make deploy.sh executable"
```

## What changes if…

**Follow-up:** “The script is executable and not on a noexec mount, but it still fails with Permission denied when run by the `deploy` user from cron, and works for you. What's different?”

<details>
<summary>Answer</summary>

The user. Check permissions from the `deploy` user's point of view: the file may be `rwx------` owned by you, or a parent directory such as your home directory may not be searchable by others (`namei -l /home/you/app/deploy.sh` shows each component). Test as that user with `sudo -u deploy /path/to/deploy.sh`. The fix is to put the script in a shared location owned by the right group (for example `/opt/app`, group `deploy`, mode `750`), not to make your home directory world-readable. Also check cron's environment: a minimal `PATH` can make commands inside the script fail with 127.

**Common mistake:** `chmod 777` to make the error go away. That lets any user change a script that runs deployments, which is a privilege-escalation path.

</details>

## Practice and references

**Exercise:** On any Linux machine or container, create `hello.sh` containing `#!/bin/sh` and `echo hi`. Reproduce exit code 126 (no execute bit) and exit code 127 (Windows line endings), then fix both. Finally, check the mount options of `/tmp` and `/dev/shm` on your machine with `findmnt`.

<details>
<summary>Answer key</summary>

Without `chmod +x`, `./hello.sh` fails with “Permission denied” and `$?` is 126. After converting the file to CRLF (for example `sed -i 's/$/\r/' hello.sh`), `./hello.sh` fails with a not-found or bad-interpreter message and `$?` is 127; `sed -i 's/\r$//' hello.sh` fixes it. `findmnt /tmp` may or may not show `noexec`; that depends on the distribution and how the machine was hardened. Nothing here needs root or the cloud.

</details>

**References**

- Official: [execve(2) — Linux manual page](https://man7.org/linux/man-pages/man2/execve.2.html) — Reading goal: list the EACCES and ENOENT causes, including noexec and interpreter scripts.
- Official: [mount(8) — Linux manual page](https://man7.org/linux/man-pages/man8/mount.8.html) — Reading goal: understand the noexec, nosuid and nodev options.
- Official: [chmod(1) — Linux manual page](https://man7.org/linux/man-pages/man1/chmod.1.html) — Reading goal: use symbolic modes such as `u+x` and `g-w`.
- Official: [git update-index](https://git-scm.com/docs/git-update-index) — Reading goal: change a file's recorded executable bit with `--chmod`.
- Official: [path_resolution(7) — Linux manual page](https://man7.org/linux/man-pages/man7/path_resolution.7.html) — Reading goal: see how directory search permission and root's capabilities affect every path lookup.
- Study: [Bash Reference Manual: Exit Status](https://www.gnu.org/software/bash/manual/html_node/Exit-Status.html) — Reading goal: learn what exit codes 126 and 127 mean.

**Related:** [F-002 cherry-pick a release fix](F-002-cherry-pick-a-release-fix.md) · [F-006 instance role instead of access keys](F-006-instance-role-instead-of-access-keys.md)
