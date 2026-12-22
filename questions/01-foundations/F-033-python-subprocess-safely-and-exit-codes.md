# F-033 · Run commands from Python safely: subprocess and exit codes

> “Your Python tool runs `kubectl` and `tar` with `os.system(f"tar czf {name}.tgz {path}")`. What can go wrong, and how should it call external commands instead?”

**ID:** F-033 · **Band:** Foundations · **Technology:** Python · **Style:** Concept · **Roles:** DevOps, SRE · **Domains:** Security, Reliability · **Also:** Linux · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Pass a list of arguments, not a shell string.** With a list, no shell parses the input, so a file name like `x; rm -rf ~` is just a strange file name.
- **Check the exit code every time.** `subprocess.run(..., check=True)` raises `CalledProcessError` on a non-zero exit; `os.system` and a bare `run()` let failures pass silently.
- **Capture output deliberately** (`capture_output=True, text=True`), and put stderr in the error message.
- **Set a timeout**, and know that it kills only the direct child. Grandchildren survive unless you kill the process group.
- You can read exit codes: 0 means success, non-zero means failure, and `-N` in Python, or 128+N in a shell, means "killed by signal N". You also know that a shell pipeline hides failures without `pipefail`.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Three things can go wrong with that line.

It's injectable. `os.system` hands the string to a shell, so if `name` comes from user input or a ticket and contains `; something`, the shell runs that too.

It ignores failures. The script carries on whether `tar` worked or not, and you won't see why it failed.

And it can hang forever, because there's no timeout.

I'd use `subprocess.run` with a list: `subprocess.run(["tar", "czf", f"{name}.tgz", path], check=True, capture_output=True, text=True, timeout=300)`. A list means no shell, so every element reaches `tar` as one literal argument. `check=True` raises `CalledProcessError` on a non-zero exit, and I'd include its `stderr` in the log. `timeout` raises `TimeoutExpired` and kills the process.

If I really need a shell feature like a pipe, I'd either do that step in Python or quote untrusted values with `shlex.quote`. If I do use a shell, I'd run bash with `pipefail` so a failure in the middle of a pipeline isn't hidden.

One subtlety: the timeout kills the direct child only. If that child is a shell that started other processes, they keep running. For those, I'd start the command in its own session and kill the whole process group.”

</details>

## How it works and why

**List versus string.** `subprocess.run(["ls", "-l", name])` calls `execve` directly: `name` arrives as one argument, whatever characters it contains. With `shell=True`, or with `os.system`, the string goes to `/bin/sh` and is parsed for `;`, `|`, `$()`, globs and so on. The Python docs say that with `shell=True` it is your responsibility to quote all whitespace and metacharacters to avoid shell injection, and that `shlex.quote()` can do this on some platforms.

**`run()` options worth knowing.**

| Option | Effect |
| --- | --- |
| `check=True` | Non-zero exit raises `CalledProcessError`, with `returncode`, `stdout` and `stderr` |
| `capture_output=True` | Collects stdout and stderr instead of letting them pass through |
| `text=True` | Returns `str` instead of `bytes` |
| `timeout=N` | Kills the child after N seconds, waits for it, then raises `TimeoutExpired` |
| `cwd=`, `env=` | Run in a set directory, with an explicit environment |
| `start_new_session=True` | Calls `setsid()` in the child, so it leads its own process group |

**Exit codes.**
- **Python** reports a child killed by signal N as `returncode == -N` (POSIX only), so SIGTERM gives `-15`.
- **Bash** uses 128+N for a fatal signal (SIGTERM gives 143), 127 for "command not found" and 126 for "found but not executable".
- **A missing program** in list form raises `FileNotFoundError` in Python before anything runs.
- **A pipeline's status** is the status of its last command, unless `pipefail` is set. So `false | cat` succeeds.

**Timeouts and process groups.** On timeout, `run()` kills the process it started. If that process is a shell, or a wrapper that forks, the grandchildren are not in that kill. Starting the command with `start_new_session=True` puts it and its descendants in a new process group, whose ID is the child's PID. `os.killpg(pid, signal.SIGKILL)` then kills them all.

The diagram contrasts the two paths for the same untrusted file name: the shell string lets the name become a second command, and the list keeps it as one argument.

```mermaid
flowchart LR
  N["name = 'report.txt; echo INJECTED'"] -->|"f-string + shell=True"| SH["/bin/sh parses ; and spaces"]
  SH -->|"command 1"| L1["ls -l report.txt"]
  SH -->|"command 2"| L2["echo INJECTED (runs)"]
  N -->|"list form"| EX["execve: ls, -l, one argument"]
  EX -->|"literal file name"| E["ls: cannot access<br/>'report.txt; echo INJECTED'"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef input fill:#dbeafe,stroke:#2563eb,color:#172554
  class N input
  class SH,L1,L2 bad
  class EX,E ok
```

## Worked example

**Each behaviour, demonstrated** (real run, Python 3.12 on Linux, `python3 -u demo.py`; the script's code is shown before each result):

```text
1 shell=True with untrusted input:            # subprocess.run(f"ls -l {name}", shell=True)
ls: cannot access 'report.txt': No such file or directory
INJECTED
2 list form, same input:                      # subprocess.run(["ls", "-l", name], ...)
  rc 2 stderr ls: cannot access 'report.txt; echo INJECTED': No such file or directory
3 check=True:                                 # ["ls", "/nope"], check=True
  CalledProcessError rc 2 stderr ls: cannot access '/nope': No such file or directory
4 missing binary:                             # ["kubectll", "version"]
  FileNotFoundError: [Errno 2] No such file or directory: 'kubectll'
5 timeout:                                    # ["sleep", "30"], timeout=2
  TimeoutExpired after 2.0s
6 killed by signal:
  list form via sh -c: -15                    # ["sh", "-c", "kill -TERM $$"]
  Popen terminate: -15
  shell reports child killed by TERM as: 143  # "sleep 5 & kill -TERM $!; wait $!"
7 pipeline exit status:
  'false | cat' rc 0
  with pipefail rc 1                          # ["bash", "-o", "pipefail", "-c", "false | cat"]
8 shlex.quote: 'report.txt; echo INJECTED'
```

Case 1 is the injection: the shell ran `echo INJECTED` as a separate command. Case 7 is why shell pipelines in scripts need `set -o pipefail`.

**Timeouts leave grandchildren running** (real run):

```python
subprocess.run("sleep 20; echo done", shell=True, capture_output=True, timeout=2)
```

`TimeoutExpired` was raised after 2.0 seconds, but `pgrep -a sleep` still showed `sleep 20` running afterwards. The timeout killed the shell, not the `sleep` it had started. The fix kills the process group:

```python
import os, signal, subprocess

def run_with_timeout(cmd, timeout):
    """Run cmd; on timeout kill its whole process group, not only the direct child."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)       # the group id equals the leader's pid
        p.communicate()
        raise
    return p.returncode, out, err
```

With `run_with_timeout(["sh", "-c", "sleep 20; echo done"], timeout=2)`, `TimeoutExpired` was raised after 2.0 seconds and `pgrep` found no `sleep` left (real run).

## What changes if…

**Follow-up:** “The command prints a lot of output, and you want to stream it to the log as it runs instead of waiting for the end. What changes?”

<details>
<summary>Answer</summary>

Use `Popen` with `stdout=subprocess.PIPE`, `stderr=subprocess.STDOUT` and `text=True`, then read `p.stdout` line by line and log each line. Finish with `p.wait()` and check `p.returncode` yourself, because there's no `check=True` there.

Two cautions:
- **Don't pipe both stdout and stderr and read only one.** If the child fills the stderr pipe buffer while you're blocked reading stdout, both sides wait forever. Merge stderr into stdout, or use `communicate()`.
- **You still need a deadline.** Track the elapsed time in the loop, or run the command under a timeout wrapper, and kill the process group if it's exceeded.

**Common mistake:** `subprocess.run(cmd, shell=True, capture_output=True)` with no `check`, then parsing `stdout` as if it succeeded. A failed command often prints nothing to stdout, so the script quietly processes an empty result, such as "no pods found", and takes the wrong action.

</details>

## Practice and references

**Exercise:** Without running it, predict the `returncode` of each call. Then run them to check:

1. `subprocess.run(["sh", "-c", "exit 3"])`
2. `subprocess.run(["sh", "-c", "kill -KILL $$"])`
3. `subprocess.run("nosuchcmd", shell=True)`
4. `subprocess.run(["bash", "-c", "set -o pipefail; false | true"])`

<details>
<summary>Answer key</summary>

1. `3`: the shell's own exit status.
2. `-9`: Python reports death by signal 9 as `-9` (POSIX only).
3. `127`: the shell couldn't find the command. No Python exception is raised, because the shell itself ran.
4. `1`: with `pipefail`, the failure of `false` becomes the pipeline's status. Without it, the result would be `0`.

Real run on Python 3.12: `3 -9 127 1`. These match the subprocess and bash exit-status documentation. They run locally with no cost.

</details>

**References**

- Official: [Python subprocess](https://docs.python.org/3/library/subprocess.html) — Reading goal: read `run()`, `check`, `timeout`, `returncode` and the security considerations for `shell=True`.
- Official: [Python os.killpg](https://docs.python.org/3/library/os.html) — Reading goal: see how to signal a whole process group.
- Official: [Bash exit status](https://www.gnu.org/software/bash/manual/html_node/Exit-Status.html) — Reading goal: learn 126, 127 and 128+N.
- Official: [Bash pipelines](https://www.gnu.org/software/bash/manual/html_node/Pipelines.html) — Reading goal: see how `pipefail` changes a pipeline's status.
- Study: [Python shlex](https://docs.python.org/3/library/shlex.html) — Reading goal: use `shlex.quote` and `shlex.split` when a shell string is unavoidable.

**Related:** [F-031 call an HTTP API safely](F-031-python-call-an-http-api-safely.md) · [F-030 parse an access log](F-030-python-parse-an-access-log-for-errors-per-path.md)
