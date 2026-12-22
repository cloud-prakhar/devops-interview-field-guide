# S-012 · Make CI fast on a huge repository: partial clone and sparse checkout

> “Our monorepo is 9 GB with full history, mostly old binary assets. Every CI job spends four minutes cloning it, even jobs that only touch one service. Some jobs need history (changelogs, change detection). How do you cut clone time without breaking them?”

**ID:** S-012 · **Band:** Senior · **Technology:** Git and GitHub · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Performance, Cost · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You can compare **full**, **shallow** (`--depth`), **blobless** (`--filter=blob:none`) and **treeless** (`--filter=tree:0`) clones, and say which jobs suit each.
- You combine partial clone with **sparse checkout** (cone mode) so a job materialises only the directories it builds.
- You know the trade-offs:
  - shallow clones break history-based commands;
  - treeless clones are slow for history walks;
  - blobless clones fetch file contents on demand, which needs network access during the job.
- You know how to do it in **GitHub Actions** (`actions/checkout` `filter`, `sparse-checkout`, `fetch-depth`) and how to get a **merge base** for change detection.
- You address the root cause too: big binaries belong in **Git LFS** or an artifact store, not in history.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd pick the clone shape per job.

For most build and test jobs that touch one service, a blobless clone plus cone-mode sparse checkout is the sweet spot. `--filter=blob:none` downloads all commits and trees but no file contents up front, and `git sparse-checkout set services/payments` checks out only that directory, so only those blobs are fetched. History commands like `git log` and `git merge-base` still work, because commits and trees are there; file contents for other paths are fetched only if a command needs them.

`actions/checkout` defaults to a shallow clone with depth 1. That's the fastest for jobs that need only the current files. But change detection and changelogs break, because there's no history to find the merge base. For those, I'd use `fetch-depth: 0` with `filter: blob:none`, which gives full history cheaply.

Treeless clones, `--filter=tree:0`, are fast for throwaway builds of the full tree. But commands that walk history through paths become very slow, because each needed tree is downloaded on demand, so I'd avoid them for anything that inspects history.

Then the root cause: 9 GB mostly from old binaries. Moving them to Git LFS or an artifact store going forward stops the growth. Rewriting history is a separate, disruptive decision.

I'd measure before and after per job: clone seconds and bytes transferred. On a small test repository I built, a blobless sparse clone of one service took 0.1 seconds and 308 KB, against 10 seconds and 115 MB for a full clone.”

</details>

## How it works and why

**Four clone shapes.**

| Shape | Command | Downloads up front | Good for | Watch out for |
| --- | --- | --- | --- | --- |
| Full | `git clone` | Everything | Long-lived developer clones | Size and time |
| Shallow | `--depth 1` | One commit's trees and blobs | Throwaway builds needing no history | No merge base, `git log` is empty; deepening later costs more |
| Blobless | `--filter=blob:none` | All commits and trees; blobs on demand | CI jobs that need history; developers | Commands touching many old file versions fetch them one batch at a time |
| Treeless | `--filter=tree:0` | All commits; trees and blobs on demand | One-off builds, then delete | History walks by path (`git log -- dir`) become very slow |

GitHub's guide to partial and shallow clones recommends blobless clones for developers and for build environments that span multiple builds. It recommends treeless clones only for automated builds that clone once and throw the repository away, and strongly advises against them for daily work.

**Sparse checkout.** `git sparse-checkout` limits the working tree to chosen directories. **Cone mode** (the default) takes directory names and is fast to evaluate. `git clone --sparse` starts with only top-level files. With a blobless clone, Git fetches only the blobs needed for the sparse directories, so bytes downloaded scale with the part you build, not the whole repository.

**Partial clone mechanics.** The remote is recorded as a **promisor**: objects it filtered out can be fetched later on demand. That needs network access to the remote during the job, and the server must allow filters. GitHub supports `blob:none` and `tree:0` filters.

**In GitHub Actions.**
- `actions/checkout` fetches one commit by default (`fetch-depth: 1`).
- Inputs: `filter` (for example `blob:none`; it overrides `sparse-checkout` if both are set), `sparse-checkout` (a list of directories), `sparse-checkout-cone-mode`, `fetch-depth` (`0` = all history).
- For change detection on a pull request, you need the base commit. With `fetch-depth: 0` plus `filter: blob:none` you get all history cheaply. Then `git diff --name-only origin/main...HEAD` lists changed paths.

**The root cause.** Binary assets checked into history make every full clone pay for every version forever. Git LFS stores large files outside normal Git objects and downloads only the versions you check out. Removing them from existing history needs a history rewrite, which changes every commit ID and needs coordinated re-clones, so treat it as a planned migration.

The diagram compares what each clone downloads. Red is heavy, purple middle, green light.

```mermaid
flowchart LR
  R["Remote: 5 commits,<br/>600 source files, 8 binaries x 5 versions"] -->|"full clone: 115 MB, 10.4 s"| F["Everything"]
  R -->|"--depth 1: 24 MB, 2.3 s"| S["Latest tree only,<br/>no history"]
  R -->|"--filter=tree:0: 24 MB, 2.5 s"| T["Commits + latest checkout,<br/>trees on demand"]
  R -->|"--filter=blob:none --sparse<br/>+ sparse-checkout set services/payments:<br/>308 KB, 0.11 s"| B["All commits and trees,<br/>200 payment files"]
  classDef heavy fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef mid fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef light fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  class R src
  class F heavy
  class S,T mid
  class B light
```

## Worked example

Real measurements from a local test (Git 2.43, cloning over `file://` from a bare repository with `uploadpack.allowFilter` enabled). The repository has 3 services × 200 small files and eight 3 MB binary files rewritten in each of 5 commits.

```text
full clone              real 10.4 s   .git 115M
--depth 1               real  2.3 s   .git  24M
--filter=tree:0         real  2.5 s   .git  24M
--filter=blob:none --sparse, then sparse-checkout set services/payments
                        real  0.11 s  .git 308K   files checked out: 200
```

In the blobless sparse clone, history still works:

```text
$ git log --oneline | wc -l
5
$ git diff --stat HEAD~1 HEAD -- services/payments
 1 file changed, 1 insertion(+)
```

The numbers are from a laptop and a local transport. Real networks add latency, but the ratios show where the bytes go: the binaries dominate everything except the blobless sparse clone.

Two GitHub Actions jobs:

```yaml
jobs:
  changes:            # needs history to find what changed
    runs-on: ubuntu-latest
    outputs:
      payments: ${{ steps.diff.outputs.payments }}
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
          filter: blob:none
      - id: diff
        env:
          BASE_REF: ${{ github.base_ref }}
        run: |
          if git diff --name-only "origin/${BASE_REF}...HEAD" | grep -q '^services/payments/'; then
            echo "payments=true" >> "$GITHUB_OUTPUT"
          fi

  payments-test:      # needs only one directory, no history
    needs: changes
    if: needs.changes.outputs.payments == 'true'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          sparse-checkout: |
            services/payments
            build-tools
      - run: make -C services/payments test
```

`github.base_ref` is set for pull request events, and it's passed through `env` rather than interpolated into the script. Remember that a required check skipped by `if:` reports success, but a workflow that never runs leaves it pending (see [S-009](S-009-monorepo-versus-polyrepo.md)).

## What changes if…

**Follow-up:** “Builds run on persistent self-hosted runners that keep the workspace between jobs. Which clone shape now, and what breaks with shallow clones there?”

<details>
<summary>Answer</summary>

On persistent runners, the cheapest operation is an incremental `git fetch` into an existing clone, so keep a **blobless** clone (or a full clone of the source part) and reuse it. Shallow clones are a poor fit: each later fetch has to negotiate around the shallow boundary, which can cost more than fetching normally, and deepening a shallow clone for a job that needs history is slow. Also clean the working tree between jobs (`git clean -ffdx` and `git reset --hard`) so state doesn't leak between builds, and watch disk growth from objects fetched on demand. `git maintenance` can keep the clone's object store compact.

**Common mistake:** setting `fetch-depth: 0` without a filter for every job “so history is available”. On a 9 GB repository that's the full download every time, which is the problem you started with.

</details>

## Practice and references

**Exercise:** Take any medium or large public repository you can clone. Time and size a full clone, a `--depth 1` clone, and a `--filter=blob:none --sparse` clone followed by `git sparse-checkout set <one directory>`. In the blobless clone, run `git log --oneline -- <that directory> | head` and note what's fast and what triggers downloads.

<details>
<summary>Answer key</summary>

The full clone is the largest and slowest. The shallow clone is small but `git log` shows only one commit. The blobless sparse clone is usually close to the shallow one in size and time, yet `git log` shows full history, because commits and trees are present. Commands that need old file contents, such as `git log -p` or `git blame` on that directory, trigger on-demand blob downloads and are slower the first time. Delete the clones afterwards; cloning public repositories costs nothing.

</details>

**References**

- Official: [git-clone: --filter, --sparse, --depth](https://git-scm.com/docs/git-clone) — Reading goal: learn the clone options and how they combine.
- Official: [git-sparse-checkout](https://git-scm.com/docs/git-sparse-checkout) — Reading goal: understand cone mode and how sparse checkouts behave.
- Official: [Partial clone (Git technical documentation)](https://git-scm.com/docs/partial-clone) — Reading goal: see how promisor remotes fetch missing objects on demand.
- Official: [Get up to speed with partial clone and shallow clone](https://github.blog/open-source/git/get-up-to-speed-with-partial-clone-and-shallow-clone/) — Reading goal: compare blobless, treeless and shallow clones with GitHub's recommendations.
- Official: [actions/checkout](https://github.com/actions/checkout) — Reading goal: use `filter`, `sparse-checkout` and `fetch-depth` in workflows.
- Study: [Git LFS](https://git-lfs.com/) — Reading goal: keep large binaries out of normal Git history.

**Related:** [S-009 monorepo versus polyrepo](S-009-monorepo-versus-polyrepo.md) · [P-015 speed up a slow CI pipeline](../02-practitioner/P-015-speed-up-a-slow-ci-pipeline.md)
