# F-016 · The CI job that passed last week now fails with “command not found”

> “Nobody changed our repository, but this morning the CI job fails with `python3.9: command not found` and then a test error about a missing package. It passed last week. How do you find out what changed, and how do you stop it happening again?”

**ID:** F-016 · **Band:** Foundations · **Technology:** GitHub Actions · **Style:** Incident · **Roles:** DevOps, SRE · **Domains:** Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You compare the **failing run with the last passing run**, not just stare at the error. If our code didn't change, something in the **environment** did.
- You know GitHub-hosted runner images are **updated regularly**, that `-latest` labels move to newer images, and that the job log's **Set up job → Runner Image** section shows which image and software the job ran on.
- You fix the cause by **declaring the toolchain** in the workflow (a setup action with an explicit version) and installing dependencies from a lock or pinned file, rather than relying on what happens to be preinstalled.
- You avoid the bad fixes: hard-coding paths to preinstalled tools, or installing whatever is newest at run time.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“If the repository didn't change, I'd look at what else did. First, I'd open the failing run and the last passing run side by side. In each log, the ‘Set up job’ section has a ‘Runner Image’ part with the image version and a link to the included software. If the image version differs, that's my lead.

Our workflow calls `python3.9` directly and installs packages with `pip install` without a lock file. So we were depending on Python 3.9 happening to be on `ubuntu-latest`. When the image moved on, that binary disappeared. The missing package is probably a knock-on effect: with a different Python, or a new release of an unpinned dependency, the install resolved differently.

The fix is to state what we need. Add `actions/setup-python` with `python-version: '3.12'` (or whichever version we've tested), call `python` rather than a versioned binary, and install from a pinned requirements file. If we need stability across OS upgrades too, use a specific runner label like `ubuntu-24.04` instead of `ubuntu-latest`, and upgrade deliberately. Then I'd re-run and confirm the image section and the Python version in the log.”

</details>

## How it works and why

**Runner images change.** Each GitHub-hosted runner job starts on a fresh virtual machine created from a runner image. GitHub's reference says the software in its images is **updated weekly**, and that `-latest` labels point to the latest stable image GitHub provides. When a new OS version becomes `-latest`, or when old tool versions are removed from an image, workflows that relied on them break, even though your repository is unchanged.

**Where to see what you ran on.** GitHub documents that workflow logs include a link to the preinstalled tools on the exact runner: expand **Set up job**, then **Runner Image**, and follow the **Included Software** link. Comparing this between a passing and a failing run is the quickest way to confirm an environment change.

**Declare the toolchain.** Setup actions such as `actions/setup-python` and `actions/setup-node` install a specific version (from a cache on the runner or by download) and put it on the `PATH`. Then the job works the same on any image that the action supports. The same principle applies to dependencies: a lock file or fully pinned requirements makes the install repeatable; open-ended ranges can install a newer release on any day.

**Pinning the runner label.** `ubuntu-24.04` stays on that OS version until GitHub retires it, while `ubuntu-latest` moves forward. Pinning gives stability but means you must plan upgrades before the old image is removed. Many teams use `-latest` for most jobs and pin only where a tool is sensitive to the OS version.

**Common causes for this kind of failure**, in order of likelihood:
1. Runner image update (tool removed or default version changed).
2. Unpinned dependency released a new version.
3. A third-party action referenced by a moving tag changed behaviour.
4. An external service the job calls was down. The error usually says so, such as a timeout or an HTTP error.

The diagram shows the diagnosis path. Amber is the comparison, red is the cause found, green is the fix.

```mermaid
flowchart TD
  F["Job fails: python3.9 not found"] -->|"Open failing and last passing run"| C["Compare Set up job → Runner Image"]
  C -->|"Image versions differ"| CAUSE["Cause: tool removed from<br/>the newer runner image"]
  C -->|"Same image"| DEP["Check dependency and action versions<br/>between the two runs"]
  CAUSE -->|"Declare toolchain"| FIX["setup-python with explicit version,<br/>pinned requirements, optional pinned runner label"]
  DEP -->|"Pin the changed item"| FIX
  FIX -->|"Re-run and read the log"| OK["Passing, with versions visible in the log"]
  classDef cmp fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class F,C,DEP cmp
  class CAUSE bad
  class FIX,OK good
```

## Worked example

**Before** (fragile):

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: python3.9 -m pip install -r requirements.txt   # depends on a preinstalled 3.9
      - run: python3.9 -m pytest
```

`requirements.txt` contains `requests` and `pytest` with no versions.

**Illustrative log comparison:**

| Item | Last passing run | Failing run |
| --- | --- | --- |
| Set up job → Runner Image → Image | ubuntu-22.04, version 2026xxxx | ubuntu-24.04, version 2026yyyy |
| Step error | — | `python3.9: command not found` |

**After** (declares what it needs):

```yaml
jobs:
  test:
    runs-on: ubuntu-24.04          # optional: pin the OS, upgrade deliberately
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
          cache: pip
      - run: python --version       # visible proof in the log
      - run: python -m pip install -r requirements.txt   # pinned versions, e.g. requests==2.32.3
      - run: python -m pytest
```

Generate pinned requirements from a working environment, for example with `pip freeze > requirements.txt` in a clean virtual environment, or with a lock tool, and commit the result.

## What changes if…

**Follow-up:** “The team asks: why not just pin everything, forever, so CI never breaks?”

<details>
<summary>Worked answer</summary>

Pinning stops surprise changes, but pins age. Old runner images are eventually retired, old language versions stop getting security fixes, and pinned dependencies accumulate known vulnerabilities. The goal is to change versions **on purpose**, not never. Pin versions in the workflow and lock files, and let a bot such as Dependabot open pull requests for updates, so each upgrade is tested by CI and reviewed like any other change. Review the runner images' deprecation announcements and move pinned labels before they're removed.

**Common mistake:** fixing the immediate failure by changing `python3.9` to `python3.12` in the script. It passes today and breaks again at the next image change, because the job still depends on what happens to be preinstalled.

</details>

## Practice and references

**Exercise:** Open any recent workflow run in a public repository you use. Find the runner image version and the Included Software link in the Set up job section. Then list every tool and dependency that job uses, and mark which are declared in the workflow or a lock file and which are assumed to be preinstalled.

<details>
<summary>Answer key</summary>

A typical result: the language runtime is declared if a setup action with a version is used; otherwise it's assumed. System tools such as `git`, `curl` and `jq` are usually assumed, which is acceptable for very stable tools. Package dependencies are declared only if a lock or pinned file is used. Anything important and assumed is a candidate for an explicit setup step. Reading public logs costs nothing and needs no account changes.

</details>

**References**

- Official: [GitHub-hosted runners reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners) — Reading goal: learn the runner labels, how `-latest` is defined, and where the log shows included software.
- Official: [Building and testing Python](https://docs.github.com/en/actions/tutorials/build-and-test-code/python) — Reading goal: see how `setup-python` selects a version and caches pip dependencies.
- Official: [GitHub-hosted runners concepts](https://docs.github.com/en/actions/concepts/runners/github-hosted-runners) — Reading goal: understand that each job gets a fresh VM from a maintained image.
- Study: [Workflow syntax — runs-on](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — Reading goal: choose between a `-latest` label and a specific version label.

**Related:** [F-014 read a GitHub Actions workflow](F-014-read-a-github-actions-workflow.md) · [F-012 revert a broken commit on main](F-012-revert-a-broken-commit-on-main.md)
