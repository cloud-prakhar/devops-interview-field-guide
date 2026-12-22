# P-010 · Recover commits after a bad rebase and force-push

> “You rebased the shared feature branch, force-pushed, and now your teammate says two of her commits from this morning are gone from GitHub. How do you get them back, and how do you stop this happening again?”

**ID:** P-010 · **Band:** Practitioner · **Technology:** Git and GitHub · **Style:** Incident · **Roles:** DevOps · **Domains:** Reliability, Security · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You stay calm because Git rarely deletes commits immediately: **reflogs** (yours and your teammate's) and other clones still hold them. You know where to look first.
- You **restore without another blind force-push**: find the lost SHAs, rebuild the branch, compare carefully, then push with `--force-with-lease` against the exact state you expect.
- You prevent recurrence: **`--force-with-lease`** (and `--force-if-includes`), no rebasing of shared branches, and **branch protection or rulesets** that block force-pushes where it matters.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd tell the team to stop pushing to that branch, so we don't pile more changes on a broken state.

Her commits almost certainly still exist. My push replaced the branch pointer on GitHub, but her clone still has them. Locally, my own reflog shows where `origin/feature` pointed before my push, because fetches record remote-tracking updates. I'd run `git reflog show origin/feature` to find the old tip, or ask her for `git log` of her branch.

Then I'd check which commits are missing: `git log --oneline <new-tip>..<old-tip>` lists commits that were on the old branch but aren't on mine now. I'd cherry-pick those onto my rebased branch, or redo the rebase with her commits included, run the tests, and push. This time I'd use `--force-with-lease=feature:<sha I just verified>`, so the push only succeeds if nobody has changed the branch since I looked.

To prevent it, we don't rebase branches other people commit to. Everyone uses `--force-with-lease` instead of `--force`. On GitHub, branch protection or a ruleset blocks force-pushes to `main` and release branches.”

</details>

## How it works and why

**Why commits survive.** A branch is just a pointer to a commit. A force-push moves the remote pointer. Commits no longer reachable from any branch become *unreachable* but aren't deleted until garbage collection prunes them, and every clone has its own copy. The **reflog** records where each ref pointed over time, *including remote-tracking refs updated by fetch and push*. Git's defaults keep reflog entries for **90 days**, and entries for commits no longer reachable from the tip for **30 days** (`gc.reflogExpire`, `gc.reflogExpireUnreachable`).

**Where to look, in order:**

| Source | Command | What it gives you |
| --- | --- | --- |
| Your reflog of the remote-tracking branch | `git reflog show origin/feature` | Old tip SHA before your push, if you had fetched it |
| Your reflog of the local branch | `git reflog show feature`; `ORIG_HEAD` right after a rebase | Your branch before the rebase |
| Teammate's clone | `git log origin/feature` *before* she fetches, or her local branch | Her commits, certainly |
| GitHub | The pull request timeline shows “force-pushed” with before/after commits; the API's repository events | The old tip SHA, to fetch if still available |

**Why `--force` was the root cause.** `git push --force` overwrites the remote branch whatever it currently points at. If your teammate pushed after your last fetch, her commits vanish. `--force-with-lease` refuses to push unless the remote branch is still at the value you expect. With an explicit `<refname>:<expect>`, you state exactly what you believe it points to. `--force-if-includes` additionally checks that what you're overwriting has been integrated locally. This protects against a background `git fetch` silently updating your remote-tracking ref.

**Rebase versus shared branches.** Rebasing rewrites commits with new SHAs. On a branch only you use, that's fine. On a branch others push to, it forces them to reconcile rewritten history and invites exactly this incident. Merge `main` into shared branches instead, or coordinate a rebase with everyone stopped.

Read the diagram top to bottom. The red box is the damaging push. Green boxes are recovery from data that still exists, and the amber box is the guarded push that closes the incident.

```mermaid
flowchart TD
  Inc["Force-push replaced origin/feature<br/>teammate's commits unreachable on GitHub"] -->|"Freeze pushes"| Find{"Where is the old tip?"}
  Find -->|"git reflog show origin/feature"| Mine["Old tip SHA from your fetch history"]
  Find -->|"Teammate's clone"| Hers["Her local branch still has the commits"]
  Mine --> Diff["git log new..old: list missing commits"]
  Hers --> Diff
  Diff -->|"cherry-pick or redo rebase, run tests"| Fixed["Rebuilt branch with all commits"]
  Fixed -->|"push --force-with-lease=feature:expected-sha"| Safe["Remote updated only if unchanged"]
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class Inc bad
  class Find,Safe q
  class Mine,Hers,Diff,Fixed good
```

## Worked example

**Assumptions:** Git 2.30+, Bash, and you fetched `origin/feature` this morning before rebasing. SHAs and output are illustrative.

```bash
git reflog show origin/feature -5
# a71f0c3 refs/remotes/origin/feature@{0}: update by push            <- your force-push
# 5d2e9b8 refs/remotes/origin/feature@{1}: fetch: fast-forward       <- includes her two commits
# 0c44d1a refs/remotes/origin/feature@{2}: fetch: fast-forward

git log --oneline a71f0c3..5d2e9b8      # commits on the old tip that are not on the new one
# 5d2e9b8 Add retry to report exporter          (teammate)
# 9e3a2f1 Fix timezone in report header         (teammate)
# ... plus your own pre-rebase commits, which now exist as rebased copies

git switch feature                      # your rebased branch, currently a71f0c3
git cherry-pick 9e3a2f1 5d2e9b8         # oldest first; resolve conflicts if any
pytest -q                               # or your test command
git range-diff 0c44d1a..5d2e9b8 main..HEAD   # sanity: compare old series with the new one
git push --force-with-lease=feature:a71f0c3 origin feature
# succeeds only if origin/feature is still a71f0c3, i.e. nobody pushed meanwhile
```

**Verify:** your teammate fetches and runs `git log --oneline origin/feature`, and her two commits appear (with new SHAs if they were cherry-picked). The pull request diff shows her changes again.

**If you had *not* fetched before your push:** your remote-tracking reflog won't contain her commits. Get the old tip from her clone (`git log origin/feature` before she fetches), or from the force-push entry in the pull request timeline, then fetch that commit from her fork or a pushed rescue branch.

## What changes if…

**Follow-up:** “Your teammate already ran `git pull` after the force-push and got a mess of conflicts. Are her commits lost now?”

<details>
<summary>Worked answer</summary>

No. A pull that conflicts doesn't delete anything. She should first abort the half-done operation (`git merge --abort` or `git rebase --abort`, depending on her pull configuration). Her local branch reflog (`git reflog show feature`) still records her branch before the pull, so `git branch rescue feature@{1}` (or the SHA from the reflog) creates a safe pointer to her commits. From there, she pushes the rescue branch, or the commits are cherry-picked onto the rebuilt `feature`. As long as it's within the reflog expiry window and nobody ran an aggressive `git gc --prune=now`, the commits are recoverable.

**Common mistake:** “fixing” it with another `git push --force` from whichever clone looks most complete, without comparing. That can erase a *third* person's work. List the missing commits explicitly (`git log new..old` both ways), rebuild deliberately, and push with a lease.

</details>

## Practice and references

**Exercise:** In a scratch setup with a bare repository and two clones, A and B, push a branch from A. Add a commit from B and push it. Then, in A *without fetching*, amend a commit and run `git push --force-with-lease`. What happens, and what would `--force` have done?

<details>
<summary>Answer key</summary>

The lease push is **rejected** (“stale info”), because the remote branch has moved past what A's remote-tracking ref expects, protecting B's commit. `--force` would have succeeded and silently dropped B's commit from the remote. Note that if A had run `git fetch` before pushing, a plain `--force-with-lease` would compare against the freshly fetched value and succeed. That is why `--force-if-includes`, or an explicit `<ref>:<sha>` lease, is safer.

</details>

**References**

- Official: [git-reflog documentation](https://git-scm.com/docs/git-reflog) — Reading goal: learn reflog syntax such as `feature@{1}` and the expiry defaults.
- Official: [git-push documentation](https://git-scm.com/docs/git-push) — Reading goal: read `--force-with-lease`, its explicit `<refname>:<expect>` form and `--force-if-includes`.
- Official: [GitHub Docs — About protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) — Reading goal: see how to block force-pushes on important branches.
- Study: [Pro Git — Maintenance and Data Recovery](https://git-scm.com/book/en/v2/Git-Internals-Maintenance-and-Data-Recovery) — Reading goal: walk through recovering a lost commit with the reflog and `git fsck`.

**Related:** [F-012 undo a broken commit on main](../01-foundations/F-012-revert-a-broken-commit-on-main.md) · [P-009 find a regression with git bisect](P-009-find-a-regression-with-git-bisect.md)
