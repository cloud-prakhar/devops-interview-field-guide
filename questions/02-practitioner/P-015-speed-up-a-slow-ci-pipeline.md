# P-015 · A 38-minute CI pipeline: cache, split, or buy a bigger runner?

> “Our pull request checks take 38 minutes on GitHub-hosted runners, and developers context-switch while they wait. Finance worries that faster CI will cost more. How would you speed it up, and how would you show the cost trade-off?”

**ID:** P-015 · **Band:** Practitioner · **Technology:** GitHub Actions · **Style:** Decision · **Roles:** DevOps, Cloud Platform · **Domains:** Performance, Cost · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You **measure first**: which steps take the time (dependency install, build, tests) and how often the pipeline runs.
- You take the **cheap wins** first:
  - dependency caching;
  - cancelling superseded runs;
  - not running work a change can't affect.
- You compare **parallel shards** with a **larger runner** on both wall-clock time and billed minutes, and you know billing **rounds each job up to a whole minute**.
- You weigh CI cost against **developer waiting time**, with clearly labelled assumptions.
- You set a **target and a check**: for example, median PR feedback under 15 minutes, reviewed monthly with billing data.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd look at the job timings to see where the 38 minutes go. Say it's 6 minutes of dependency install, 7 of build and 25 of tests, all in one job on a standard 2-core Linux runner.

Then the cheap wins. Caching dependencies with the setup action's built-in cache usually turns minutes of install into seconds, which saves time *and* money. A concurrency group with `cancel-in-progress` stops paying for runs that a newer push has already made obsolete. And path filters or test selection stop running everything for a docs change.

For the tests, there are two options. Shard them across parallel jobs: wall time drops to roughly build plus a quarter of the tests, but each shard repeats checkout and setup, and each job is billed rounded up to the minute, so total minutes go up a little. Or use a larger runner and run tests in parallel processes on more cores: simpler YAML, and it bills at a higher per-minute rate for fewer minutes. Both end up costing roughly the same in my example, so I'd pick based on how well the tests parallelise and whether we need to scale beyond one machine.

To show finance, I'd put CI cost next to the waiting cost. At current list rates the difference between options is tens of dollars a month. A developer blocked waiting for even part of 20 extra minutes, more than a hundred times a day, costs far more than that. I'd make that assumption explicit, then confirm with the billing report and the median PR wait time after the change.”

</details>

## How it works and why

**Where time goes.** The run's job and step timings show the split. Look at the median and the slowest 10% over a few weeks, not one run.

**Cheap wins that save time and money.**
- **Dependency caching**. `actions/setup-python` (and similar setup actions) has a `cache:` input that keys the cache on the lock file. See [F-017](../01-foundations/F-017-ci-matrix-and-dependency-cache.md).
- **Cancel superseded runs.** A `concurrency` group with `cancel-in-progress: true` cancels the running workflow when a new push arrives on the same branch, so you don't pay for results nobody will read.
- **Do less.** Path filters for whole workflows, or test-impact selection inside one. Be careful with required checks: a filtered-out required workflow leaves the PR pending (see [P-012](P-012-rulesets-codeowners-and-required-checks.md)).

**Making the remaining work faster.**

| Option | Wall time | Billed minutes | Notes |
| --- | --- | --- | --- |
| Shard tests across N jobs (matrix) | Build + tests ÷ N + setup | Rise: setup repeats in each job, and each job rounds up to a whole minute | Scales past one machine; a flaky shard can be re-run alone |
| Larger runner, parallel processes | Build and tests ÷ speed-up from cores | Fewer minutes at a higher rate | Simple YAML; needs tests that run safely in parallel; Team or Enterprise Cloud plans only |
| Self-hosted or autoscaled runners | Depends | No GitHub-hosted runner charge, but you pay for and run the machines | Adds operational work and security responsibility |

**Pricing facts used below** (GitHub's runner pricing reference, per minute, USD): Linux 2-core 0.006, Linux 4-core 0.012, Linux 8-core 0.022, Linux 16-core 0.042. GitHub rounds each job's minutes up to the nearest whole minute. Larger runners are available only on the Team and Enterprise Cloud plans and aren't free for public repositories.

The diagram shows the order of work. Green steps reduce both time and cost; purple steps trade cost for time.

```mermaid
flowchart LR
  M["Measure step timings<br/>and runs per day"] -->|"biggest cheap win"| C["Cache dependencies"]
  C -->|"stop paying for obsolete runs"| X["Cancel superseded runs"]
  X -->|"skip unaffected work"| F["Path filters or test selection"]
  F -->|"still too slow?"| D{"Tests parallelise<br/>in one machine?"}
  D -->|"yes"| L["Larger runner,<br/>parallel processes"]
  D -->|"no, or need more scale"| S["Shard across jobs"]
  classDef m fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef win fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef trade fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class M,D m
  class C,X,F win
  class L,S trade
```

## Worked example

### Worked cost exercise

**Assumptions (hypothetical, except the per-minute rates):**
- 120 pipeline runs per working day, 22 working days a month: 2,640 runs.
- Today, one job on Linux 2-core: dependencies 6 min, build 7 min, tests 25 min = 38 min.
- Caching cuts dependency install to 1 min.
- On an 8-core runner, the build takes 2.5 min and tests run about 3.5 times faster (about 7.1 min).
- Sharding: one build job, then 4 test shards; each shard spends 1.25 min on checkout, cache restore and artifact download, plus 6.25 min of tests.

**CI cost per month**, using GitHub's rates and rounding each job up to a whole minute:

| Option | Billed minutes per run | Rate | Cost per run | Cost per month | Wall time per run |
| --- | --- | --- | --- | --- | --- |
| Today | 38 | 0.006 | 0.228 | **601.92** | 38 min |
| A: cache | 33 | 0.006 | 0.198 | **522.72** | 33 min |
| A + 4 shards | 8 (build) + 4 × 8 (7.5 rounded up) = 40 | 0.006 | 0.240 | **633.60** | about 15.5 min |
| A + 8-core runner | 1 + 2.5 + 7.1 = 10.6, rounded up to 11 | 0.022 | 0.242 | **638.88** | about 11 min |

**Waiting cost (hypothetical):** suppose a quarter of each minute saved would otherwise be lost to waiting and context switching, valued at USD 1.00 per developer-minute.
- Shards save 38 − 15.5 = 22.5 min per run: 2,640 × 22.5 × 0.25 × 1.00 ≈ **USD 14,850 a month**.
- The 8-core runner saves 27 min per run: 2,640 × 27 × 0.25 × 1.00 ≈ **USD 17,820 a month**.

**Reading the result.**
- Caching alone *saves* about USD 79 a month and 5 minutes per run: do it first.
- Both fast options cost about USD 110–117 a month more than caching alone, about USD 32–37 more than today.
- Against even a cautious estimate of waiting cost, that's small. If cancelling superseded runs removes, say, 20% of runs, the shard option drops to about USD 507 a month, below today's cost.

The choice between shards and a larger runner then rests on engineering, not price: whether the tests parallelise safely on one machine.

The concurrency setting and a sharded test job:

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.head_ref || github.run_id }}
  cancel-in-progress: true

jobs:
  test:
    needs: build
    runs-on: ubuntu-latest
    strategy:
      matrix:
        shard: [1, 2, 3, 4]
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -r requirements.txt
      - run: python -m pytest --splits 4 --group ${{ matrix.shard }}
```

The `--splits` and `--group` options (groups numbered from 1) come from the `pytest-split` plugin. It balances groups using a `.test_durations` file recorded with `pytest --store-durations` and committed to the repository. Use whatever splitting your test runner supports.

## What changes if…

**Follow-up:** “After moving to shards, the median dropped to 16 minutes, but every few runs one shard takes 20 minutes and the others 4. What's wrong?”

<details>
<summary>Answer</summary>

The shards are unbalanced. Splitting by test count or file name puts slow tests together. Split by **measured duration** instead. For example, `pytest-split` reads a stored `.test_durations` file, so each group gets roughly equal time; refresh the file when the suite changes a lot. Also look at that slowest shard for one or two very slow tests (integration tests waiting on real services, long sleeps) that deserve fixing or their own job. Wall time is set by the slowest shard, so balancing matters more than adding shards.

**Common mistake:** adding more shards to fix it. Each shard adds fixed setup minutes and another rounded-up job, so cost goes up while the slow shard stays slow.

</details>

## Practice and references

**Exercise:** Redo the cost table for a team with 40 runs per day, using a 16-core runner instead of 8-core, assuming the tests finish in 4 min and the build in 2 min. Is it worth it compared with the 8-core runner?

<details>
<summary>Answer key</summary>

Runs per month: 40 × 22 = 880. 16-core: 1 + 2 + 4 = 7 min × 0.042 = USD 0.294 per run, about **USD 258.72** a month, wall time about 7 min. 8-core: 11 min × 0.022 = USD 0.242 per run, about **USD 212.96** a month, wall time about 11 min. The 16-core runner costs about USD 46 more a month to save about 4 minutes per run: 880 × 4 × 0.25 × 1.00 = USD 880 of hypothetical waiting cost. It's worth it if the tests really scale to 16 cores, which you should measure first, because many suites stop scaling well before that.

</details>

**References**

- Official: [Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) — Reading goal: find the per-minute rates and the rounding rule.
- Official: [Larger runners](https://docs.github.com/en/actions/concepts/runners/larger-runners) — Reading goal: learn what larger runners offer and which plans include them.
- Official: [Control workflow concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) — Reading goal: use `cancel-in-progress` with a per-branch group.
- Official: [Running variations of jobs in a workflow](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations) — Reading goal: build the matrix for test shards.
- Official: [DORA: Continuous integration](https://dora.dev/capabilities/continuous-integration/) — Reading goal: see why fast feedback matters to delivery performance.
- Study: [pytest-xdist documentation](https://pytest-xdist.readthedocs.io/en/stable/) — Reading goal: run tests in parallel processes on a larger runner.
- Study: [pytest-split on PyPI](https://pypi.org/project/pytest-split/) — Reading goal: split a test suite into duration-balanced groups.

**Related:** [F-017 CI matrix and dependency cache](../01-foundations/F-017-ci-matrix-and-dependency-cache.md) · [P-014 reusable workflows versus composite actions](P-014-reusable-workflows-versus-composite-actions.md)
