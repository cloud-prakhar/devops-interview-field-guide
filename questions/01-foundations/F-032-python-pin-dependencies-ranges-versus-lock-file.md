# F-032 · Pin Python dependencies: version ranges or a lock file?

> “Your deploy tool's `requirements.txt` just says `requests`. A new release broke the pipeline on a Monday morning. How would you manage its dependencies from now on?”

**ID:** F-032 · **Band:** Foundations · **Technology:** Python · **Style:** Decision · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Ranges and pins do different jobs.** A library declares compatible ranges (`requests>=2.31,<3`). An application or tool you deploy installs an exact, locked set.
- **Lock the whole tree**, not only the packages you named: one line for `requests` installed five packages.
- **Hashes protect against changed or swapped files.** In hash-checking mode, pip refuses any download whose hash doesn't match the file.
- **Use a fresh virtual environment per tool**, recreated from the lock file, never copied between machines.
- **Updates are deliberate.** Regenerate the lock, review the diff and let tests run, on a schedule, instead of picking up whatever was published that morning.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A bare `requests` means every install picks up the newest release, plus whatever new versions of its dependencies appeared. So two runs a day apart can get different code. That's what broke us.

Because this is a tool we deploy, not a library others import, I'd split it into two files.

The first is a short input file listing what we actually use, with compatible ranges, like `requests>=2.31,<3`. That says what we're willing to accept.

The second is a lock file, generated from the input, with every package in the tree at an exact version and with its sha256 hash. One line for requests turned into five packages: requests, urllib3, idna, certifi and charset-normalizer. CI installs only from the lock file, with `--require-hashes`, into a fresh virtual environment. Every run then gets the same files, and a tampered or swapped download fails the install instead of running.

Updates become a change like any other. On a schedule, or when there's a security advisory, someone regenerates the lock, the diff shows exactly which versions moved, and the tests run before it merges.

If we were publishing a library, I'd do the opposite in its metadata: declare ranges and not pin, so it doesn't conflict with other packages in the user's environment.”

</details>

## How it works and why

**Abstract versus concrete requirements.** The Python Packaging User Guide draws the line clearly:
- A package's own metadata (`install_requires`, or `dependencies` in `pyproject.toml`) lists *abstract* requirements: names and version ranges. It is not considered best practice to pin exact versions or list sub-dependencies there, because that is overly restrictive for users.
- Requirements files are for *repeatable installations of a complete environment*, and often pin exact versions.

**Levels of repeatability** (from pip's "Repeatable installs" page):

| Level | What you write | What it protects against |
| --- | --- | --- |
| Unpinned | `requests` | Nothing; you get the latest each time |
| Range | `requests>=2.31,<3` | Major-version breaks in direct dependencies only |
| Pinned tree | every package `==` an exact version | New releases of anything in the tree |
| Pinned with hashes | `==` plus `--hash=sha256:...` | Also changed or substituted files |

**Hash-checking mode.** When any line has a hash, or you pass `--require-hashes`, pip demands a hash for every requirement and checks each downloaded file against it. pip's "Secure installs" page also recommends `--only-binary :all:`, so no source distribution's build code runs during install.

**Lock file formats.** PEP 751 (status Final, accepted 31 March 2025) defines a standard lock file, `pylock.toml`. pip 26.3.1 has an **experimental** `pip lock` command that writes one. Its docs say the lock is only guaranteed for the current Python version and platform, which matters if CI runs on Linux and laptops on macOS. Installing with `pip install -r pylock.toml` also works, with an experimental-feature warning. A hash-pinned `requirements.txt` is the long-established format and works everywhere.

**Virtual environments.** The `venv` docs say an environment is not movable or copyable; its scripts contain absolute paths. Recreate it from the lock file instead of copying it.

The diagram shows the flow: people edit the short input file, a tool resolves it into the lock, and every install uses only the lock.

```mermaid
flowchart LR
  I["requirements.in<br/>requests>=2.31,<3"] -->|"resolve (pip lock)"| L["lock file<br/>5 packages, == and sha256"]
  L -->|"review the diff in a PR"| R["merged lock"]
  R -->|"pip install --require-hashes"| C["fresh venv in CI"]
  R -->|"same command"| D["fresh venv on laptop"]
  X["tampered or<br/>changed file"] -->|"hash mismatch"| F["install fails"]
  classDef human fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class I,R human
  class L,C,D ok
  class X,F bad
```

## Worked example

All real runs, Python 3.12, pip 26.3.1, in a scratch directory. The version numbers are whatever PyPI served on the verification date; yours will differ.

**One range, five packages:**

```text
$ cat requirements.in
requests>=2.31,<3
$ python3 -m venv .venv && . .venv/bin/activate
$ pip install -r requirements.in && pip freeze
certifi==2026.11.20
charset-normalizer==3.5.3
idna==3.22
requests==2.34.2
urllib3==2.8.1
```

**Lock the tree** with the experimental `pip lock`:

```text
$ pip lock -r requirements.in -o pylock.toml
$ head -12 pylock.toml
lock-version = "1.0"
created-by = "pip"

[[packages]]
name = "certifi"
version = "2026.11.20"

[[packages.wheels]]
name = "certifi-2026.11.20-py3-none-any.whl"
url = "https://files.pythonhosted.org/packages/.../certifi-2026.11.20-py3-none-any.whl"

[packages.wheels.hashes]
```

The same five packages, converted to a hash-pinned `requirements.txt` with a few lines of `tomllib` (hashes shortened here):

```text
certifi==2026.11.20 --hash=sha256:7422df2524...
charset-normalizer==3.5.3 --hash=sha256:e5e4785d8a...
idna==3.22 --hash=sha256:31a31af133...
requests==2.34.2 --hash=sha256:2a0d60c172...
urllib3==2.8.1 --hash=sha256:12e17a1ecf...
```

**Install in a fresh environment, then try a tampered hash:**

```text
$ python3 -m venv v2 && v2/bin/pip install --require-hashes --only-binary :all: -r requirements.txt
$ v2/bin/pip freeze          # identical five lines

$ v3/bin/pip install --no-cache-dir --require-hashes -r tampered.txt
ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE. ...
    requests==2.34.2 from https://files.pythonhosted.org/.../requests-2.34.2-py3-none-any.whl:
        Expected sha256 0a0d60c172f83ac6...
             Got        2a0d60c172f83ac6...
```

**Hash mode is all or nothing:**

```text
$ echo "requests==2.34.2" > nohash.txt
$ v3/bin/pip install --require-hashes -r nohash.txt
ERROR: Hashes are required in --require-hashes mode, but they are missing from some requirements. ...
    requests==2.34.2 --hash=sha256:2a0d60c172...
```

pip prints the hash the downloaded file actually had. Treat that as a convenience for bootstrapping, not as proof the file is genuine.

## What changes if…

**Follow-up:** “Six months later the lock file is pinned to versions with known vulnerabilities. Doesn't pinning make security worse?”

<details>
<summary>Answer</summary>

Only if nobody updates the lock. Pinning decides *when* you take a change, not *whether*. Make updates routine:
- **Scheduled updates:** regenerate the lock weekly or monthly in an automated pull request, with tests.
- **Advisory-driven updates:** scan the lock file for known vulnerabilities in CI. GitHub's dependency graph and Dependabot alerts can read requirements files. Raise an update when an alert fires.
- **Small diffs:** frequent updates move a few versions at a time and are easy to review. A two-year-old lock moves everything at once.

The unpinned alternative isn't safer: you still take vulnerable versions, plus whatever broken or malicious release appears, and you can't tell which version ran on any given day.

**Common mistake:** pinning only the direct dependency (`requests==2.34.2`) and calling it locked. The four transitive packages still float, and a new `urllib3` can still break or change your build.

</details>

## Practice and references

**Exercise:** In a scratch directory, create a venv, install `requests` from a range, and run `pip freeze > requirements.txt`. Then answer: is that file a lock file? What is it missing compared with the hash-pinned version above, and what happens if you add `--hash` to only one line?

<details>
<summary>Answer key</summary>

It pins every package in the tree with `==`, so it's a pinned tree, but it has no hashes. A changed or substituted file with the same version number would still install.

If you add a hash to only one line, hash-checking mode switches on for the whole file. pip then refuses to install, listing every requirement without a hash and the hash its download actually had. That's the "Hashes are required in --require-hashes mode" error above (real run). pip notes that the mode turns on automatically when any package has a hash.

The downloads are read-only from PyPI and free. Delete the scratch directory afterwards.

</details>

**References**

- Official: [install_requires vs requirements files](https://packaging.python.org/en/latest/discussions/install-requires-vs-requirements/) — Reading goal: learn why libraries declare ranges and environments pin.
- Official: [pip: Repeatable installs](https://pip.pypa.io/en/stable/topics/repeatable-installs/) — Reading goal: walk through pinning, hash-checking and stricter levels of repeatability.
- Official: [pip: Secure installs](https://pip.pypa.io/en/stable/topics/secure-installs/) — Reading goal: see hash-checking mode and `--only-binary :all:`.
- Official: [pip lock](https://pip.pypa.io/en/stable/cli/pip_lock/) — Reading goal: note that it is experimental and the lock is platform-specific.
- Official: [PEP 751 – pylock.toml](https://peps.python.org/pep-0751/) — Reading goal: read the motivation for a standard lock file format.
- Official: [Python venv](https://docs.python.org/3/library/venv.html) — Reading goal: understand why environments are recreated, not copied.
- Study: [Install packages in a virtual environment using pip and venv](https://packaging.python.org/en/latest/guides/installing-using-pip-and-virtual-environments/) — Reading goal: practise creating a venv and installing from a requirements file.

**Related:** [F-031 call an HTTP API safely](F-031-python-call-an-http-api-safely.md)
