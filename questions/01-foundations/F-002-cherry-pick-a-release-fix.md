# F-002 · Bring one fix into tonight’s release

> “We need one fix from a feature branch for tonight’s release. The rest of that branch isn’t ready. How would you bring just the fix across?”

**ID:** F-002 · **Band:** Foundations · **Technology:** Git and GitHub · **Style:** Hands-on · **Roles:** DevOps · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You never touch the release branch directly. You cut a short-lived **work branch from the release branch**, cherry-pick onto that, and send it through a pull request (PR) and CI like any other change.
- You check whether the fix **depends on other commits** in the feature branch before copying it, and you know how to handle a conflict, or back out with `--abort`.
- You record where the change came from (`-x`) and say how you would prove the release build still works.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd use `git cherry-pick`, which copies the change made by one commit onto another branch as a new commit.

First I find the exact commit with `git log` on the feature branch and read it with `git show`. That tells me it only contains the fix. I also check that it doesn't rely on code from earlier, unfinished commits on that branch. If the fix is spread over two commits, I pick both, oldest first.

Then I update my local copy of the release branch from the remote. I create a work branch from it, something like `fix/login-timeout-release`, and run `git cherry-pick -x <sha>`. The `-x` adds a ‘cherry picked from commit …’ line, so reviewers and auditors can trace it.

If there's a conflict, I resolve it by hand, `git add` the files and run `git cherry-pick --continue`. If it gets confusing, `git cherry-pick --abort` puts me back exactly where I started.

Then I build and run the tests locally. I push the work branch and open a PR into the release branch, so CI and a reviewer see exactly one small change. After the release I make sure the fix also reaches `main`, so it doesn't regress in the next release.”

</details>

## How it works and why

**What cherry-pick actually does.** Git commits are snapshots that point to a parent. `git cherry-pick <commit>` works out the difference between that commit and its parent and applies that difference to your current branch. It then records the result as a **new commit** with a new SHA, a new parent and (by default) the same message and author. The Git documentation states it requires a clean working tree before it starts.

**Why not merge the feature branch?** A merge brings across *every* commit reachable from the feature branch, including the unfinished work you were asked to leave out. Cherry-pick copies only what you name.

**Why a work branch instead of picking straight onto `release/…`?** Release branches are normally protected. Even if they are not, going through a PR gives you CI on the exact release code, a reviewer, and an audit trail. If something goes wrong you delete a throwaway branch, not repair a shared one.

**The dependency check.** A fix commit may call a helper function that was introduced two commits earlier on the same branch. Cherry-picking just the fix would then fail to compile, or worse, compile against an older helper with different behaviour. Two quick checks catch most cases:

1. `git show <sha>` — read the whole diff. Does it reference names that do not exist on the release branch?
2. `git log --oneline origin/release/2026.12..origin/feature/checkout -- <files the fix touches>` — lists other unreleased commits that touched the same files. If one is a prerequisite, pick it too (oldest first) or ask the author for a standalone fix.

**Conflicts.** If the release branch's version of a file differs from what the fix expected, Git stops. It marks the conflict in the file with `<<<<<<<`, `=======` and `>>>>>>>` markers and leaves the operation “in progress”. You either resolve, `git add` and `--continue`, or `--abort` to return to the pre-pick state. `--skip` drops the current commit and moves on, which is rarely what you want when picking one fix.

**The `-x` flag.** It appends `(cherry picked from commit <sha>)` to the message. The Git docs note this is useful for commits picked from a publicly visible branch. Reviewers can then compare against the original, and later audits can trace a release change back to its source.

The flow below starts at the blue update step. Amber boxes are decisions you make, and green boxes are the safe paths forward. The red box is the escape hatch that returns you to the starting point.

```mermaid
flowchart TD
  Start["Update release branch from origin"] -->|Create| Work["Work branch from release"]
  Work -->|Inspect fix with git show and git log| Dep{"Fix depends on<br/>other unreleased commits?"}
  Dep -->|Yes| Both["Pick prerequisite commits too,<br/>oldest first, or ask for a standalone fix"]
  Dep -->|No| Pick["git cherry-pick -x sha"]
  Both -->|Then| Pick
  Pick -->|Applies cleanly| Test["Build and run tests"]
  Pick -->|Conflict| Resolve{"Resolve confidently?"}
  Resolve -->|Yes: edit, git add, --continue| Test
  Resolve -->|No| Abort["git cherry-pick --abort<br/>back to start"]
  Test -->|Pass| PR["Push work branch,<br/>PR into release branch"]
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef decide fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class Start,Work step
  class Dep,Resolve decide
  class Pick,Both,Test,PR good
  class Abort stop
```

## Worked example

**Assumptions:** Git 2.23 or newer (for `git switch`), Bash, a remote called `origin`, a release branch `release/2026.12` and a feature branch `feature/checkout`. Commit IDs and output are illustrative.

```bash
git fetch origin                                     # get the latest remote state
git log --oneline origin/feature/checkout -6         # find the fix
# 7c1e9a4 WIP new checkout page                      <- not ready
# 3b2f0d1 Fix login timeout when session cookie is missing   <- the fix
# a9d4e22 Add session helper get_session_or_none     <- possible prerequisite?
git show 3b2f0d1                                     # read the full diff
# ... diff calls get_session_or_none() ...           <- uses a helper from a9d4e22!
git grep -n "def get_session_or_none" origin/release/2026.12 || echo "helper missing on release"
# helper missing on release                          <- so the fix needs a9d4e22 too

git switch -c fix/login-timeout-release origin/release/2026.12
git cherry-pick -x a9d4e22 3b2f0d1                   # oldest first
# CONFLICT (content): Merge conflict in app/auth.py
git status                                           # shows "You are currently cherry-picking commit a9d4e22"
# edit app/auth.py, keep release logic + new helper, remove conflict markers
git add app/auth.py
git cherry-pick --continue                           # then Git moves on to 3b2f0d1
python -m pytest -q                                  # or your project's test command
git log --oneline -3
# e51a0bb Fix login timeout when session cookie is missing
# 0d77c3f Add session helper get_session_or_none
git push -u origin fix/login-timeout-release         # then open a PR into release/2026.12
```

**Verify the result.** The PR diff should show only the helper and the fix. `git log -1 --format=%B` should end with `(cherry picked from commit 3b2f0d1…)`. CI on the release branch should pass.

**What can go wrong.**
- You picked onto the wrong branch: check `git status` before picking. If you notice mid-way, `--abort`.
- You resolved the conflict by keeping the feature-branch version of a whole file. That silently brings in unfinished work. Review the final diff against the release branch (`git diff origin/release/2026.12`), not just the conflict hunk.

## What changes if…

**Follow-up:** “The fix on the feature branch was a merge commit, not a normal commit. What happens?”

<details>
<summary>Worked answer</summary>

`git cherry-pick <merge-sha>` fails, because a merge has two parents and Git does not know which side to diff against. The docs describe `-m <parent-number>` (`--mainline`) for this. `-m 1` means “treat parent 1 as the base and replay what the other side brought in”. That usually means *everything* from the merged branch, which may include more than the fix. It is normally better to pick the individual non-merge commit that contains the fix.

**Common mistake:** “fixing” the duplicate afterwards by force-pushing the release branch, or later rebasing so the original and the cherry-picked commit both appear. When the feature branch later merges to `main`, Git normally handles the identical change cleanly. If the fix was edited during conflict resolution, expect a small conflict there and resolve it once. Don't rewrite shared branches to make history look tidy.

</details>

## Practice and references

**Exercise:** In a local practice repository, create `release` from `main`. On a `feature` branch, add a helper function in one commit and a fix that calls it in the next. Cherry-pick **only** the fix onto a work branch from `release` and run a script that imports the code. Then abort, and repeat picking both commits.

<details>
<summary>Answer key</summary>

Picking only the fix applies cleanly (or conflicts) but the script fails with a `NameError` or a similar “undefined” error, because the helper is missing. Picking `helper fix` in order succeeds, and `git log -2 --format=%B` shows two `(cherry picked from commit …)` trailers. The lesson is that a clean apply is not the same as a working change.

</details>

**References**

- Official: [git-cherry-pick documentation](https://git-scm.com/docs/git-cherry-pick) — Reading goal: read `-x`, `-m/--mainline`, and the `--continue`/`--abort`/`--skip` sequencer options.
- Official: [GitHub Docs — About protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) — Reading goal: see why the release branch should only change through a PR with required checks.
- Study: [Pro Git — Maintaining a Project](https://git-scm.com/book/en/v2/Distributed-Git-Maintaining-a-Project) — Reading goal: read the “Rebasing and Cherry-Picking Workflows” part and compare when maintainers merge versus pick.

**Related:** [F-001 what a merge leaves in history](F-001-merge-vs-squash-on-github.md)
