# F-017 · Build a CI workflow that tests three Python versions and caches dependencies

> “Our library must support Python 3.11, 3.12 and 3.13 on Linux, and the CI job spends four minutes installing dependencies on every run. Write me a workflow that tests all three versions and makes the installs faster. How would you show it's actually faster?”

**ID:** F-017 · **Band:** Foundations · **Technology:** GitHub Actions · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Performance, Cost · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You use a **matrix** (`strategy.matrix`) so one job definition runs once per Python version, in parallel.
- You know **`fail-fast`** defaults to true, so one failing version cancels the others, and you choose deliberately whether that's what you want.
- You add a **dependency cache** keyed on the dependency file's hash, either through the setup action's built-in `cache:` option or `actions/cache`, and you know caches are evicted when unused for 7 days and limited in total size.
- You **measure**: compare step timings and check whether the cache was actually hit.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd define one `test` job with a matrix over `python-version: ['3.11', '3.12', '3.13']`. GitHub creates three jobs from it and runs them in parallel, each on its own runner. I'd set `fail-fast: false`, because for a library I want to see every version's result. The default cancels the rest when one fails.

For speed, `actions/setup-python` has a built-in `cache: pip` option. It stores pip's download cache, keyed on a hash of the requirements file, so when dependencies haven't changed the packages come from the cache instead of being downloaded. Because Python version is part of the key, each matrix entry has its own cache.

To prove it's faster, I'd compare the install step's duration on the first run, which is a cache miss, with the second run, which should be a hit. The setup step's log says whether a cache was restored. I'd also remember the limits: caches not used for 7 days are evicted, and a repository has 10 GB of cache storage by default, so caching huge or rarely used things can push out the useful ones.”

</details>

## How it works and why

**Matrix.** `jobs.<job_id>.strategy.matrix` defines variables; GitHub generates one job for each combination and exposes the values in the `matrix` context. A matrix can generate at most 256 jobs per workflow run. Useful options:
- `fail-fast` (default **true**): if any matrix job fails, GitHub cancels the matrix jobs still in progress or queued. Set it to `false` when each combination's result matters on its own.
- `max-parallel`: limits how many matrix jobs run at once, for example to protect a shared test service.
- `include` / `exclude`: add or remove specific combinations.

**Caching.** Each job starts on a fresh runner, so without a cache every run downloads every dependency again. The dependency cache stores files under a **key**:
- An **exact key match** is a cache hit and restores the files.
- Otherwise `restore-keys` are tried in order for a partial match, so you get an older but useful cache.
- If nothing is found on the current branch, the cache action also looks on the default branch, within the access restrictions GitHub documents.
- **Limits:** entries not accessed in over 7 days are removed. Total cache size is 10 GB per repository by default (administrators can raise it; usage beyond 10 GB is billed). When the limit is reached, the least recently used caches are evicted.

**Setup actions do it for you.** `actions/setup-python` with `cache: pip` caches pip's download cache, using the requirements file to build the key. That's simpler and less error-prone than writing your own `actions/cache` step.

**Why it matters for cost and speed.** On GitHub-hosted runners, minutes on private repositories count against your plan. A cache that saves three minutes on each of three matrix jobs saves nine runner-minutes per push.

The diagram shows one push producing three matrix jobs, each restoring its own cache. Blue is the trigger, green is a cache hit, amber is a miss that then saves a cache.

```mermaid
flowchart LR
  P["Push"] -->|"matrix: 3 versions"| J1["test, Python 3.11"]
  P -->|"matrix: 3 versions"| J2["test, Python 3.12"]
  P -->|"matrix: 3 versions"| J3["test, Python 3.13"]
  J1 -->|"key matches: restore"| H1["Cache hit, install in seconds"]
  J2 -->|"key matches: restore"| H2["Cache hit, install in seconds"]
  J3 -->|"new requirements hash: miss"| M3["Download, then save new cache"]
  classDef ev fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef hit fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef miss fill:#fef3c7,stroke:#d97706,color:#78350f
  class P,J1,J2,J3 ev
  class H1,H2 hit
  class M3 miss
```

## Worked example

```yaml
name: test
on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.11", "3.12", "3.13"]
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip
          cache-dependency-path: requirements-dev.txt
      - run: python -m pip install -r requirements-dev.txt
      - run: python -m pytest -q
```

**Measure it** (illustrative timings from two consecutive runs):

| Job | Install step, run 1 (miss) | Install step, run 2 (hit) |
| --- | --- | --- |
| Python 3.11 | 3 min 52 s | 41 s |
| Python 3.12 | 3 min 49 s | 39 s |
| Python 3.13 | 4 min 05 s | 44 s |

The time doesn't drop to zero: pip still installs the packages, it just doesn't download them. If installation itself is slow (for example compiling packages), consider caching built wheels or a virtual environment, keyed on the Python version and dependency hash.

Check that the cache exists, and how large it is, from the command line:

```bash
gh cache list --repo <your-org>/<your-repo>
```

## What changes if…

**Follow-up:** “Someone adds Windows and macOS to the matrix. What happens to cost and to the cache?”

<details>
<summary>Worked answer</summary>

The job count triples (3 versions × 3 operating systems = 9 jobs). On private repositories, GitHub-hosted Windows and macOS runners consume minutes at higher rates than Linux, so check the billing documentation before adding them everywhere. The cache key from `setup-python` includes the runner OS, so each OS gets its own caches, which adds storage toward the 10 GB limit. A common compromise: run the full OS matrix on pushes to `main` and nightly, and only Linux on pull requests.

**Common mistake:** caching with a fixed key such as `pip-cache`. The first cache is saved once and restored forever, even after dependencies change, so installs slowly get slower again and people think caching “doesn't work”.

</details>

## Practice and references

**Exercise:** In a personal test repository, add the workflow above with a small `requirements-dev.txt`. Run it twice and record the install step durations. Then change one dependency's version, run again, and explain what happened to the cache.

<details>
<summary>Answer key</summary>

Run 1 is a miss and saves a cache per Python version; run 2 hits and installs faster. After changing a version, the requirements hash changes, so the key no longer matches. It's a miss for that run, a new cache is saved, and the old one ages out after 7 days without use. `gh cache list` shows several entries with different keys. Use a public repository to avoid using private minutes, and delete it afterwards if you don't need it.

</details>

**References**

- Official: [Running variations of jobs in a workflow](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations) — Reading goal: build a matrix and control failures and concurrency.
- Official: [Dependency caching reference](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching) — Reading goal: learn key matching, restore keys, access restrictions and eviction limits.
- Official: [Workflow syntax — strategy](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — Reading goal: confirm the fail-fast default and the 256-job matrix limit.
- Study: [Building and testing Python](https://docs.github.com/en/actions/tutorials/build-and-test-code/python) — Reading goal: see the setup-python matrix and `cache: pip` examples.

**Related:** [F-014 read a GitHub Actions workflow](F-014-read-a-github-actions-workflow.md) · [F-016 workflow fails after a runner update](F-016-workflow-fails-after-runner-update.md)
