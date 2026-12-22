# F-012 · Undo a broken commit that everyone has pulled

> “You merged a change to `main` twenty minutes ago and now the build is red for the whole team. Several people have already pulled it. How do you undo it?”

**ID:** F-012 · **Band:** Foundations · **Technology:** Git and GitHub · **Style:** Incident · **Roles:** DevOps · **Domains:** Reliability, Architecture · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You restore service first. You use **`git revert`**, which adds a new commit that undoes the change, rather than `git reset` plus a force-push, which rewrites history other people already have.
- You handle the **merge-commit case** (`-m 1`) and send the revert through the normal pull-request checks.
- You **communicate** and later **re-land** the fixed change properly, knowing that a reverted merge can't simply be merged again.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd tell the team in our channel: ‘I broke main with PR #812, reverting now, please don't merge on top.’

Then I'd revert rather than fix forward, because it's the fastest safe way back to green. On GitHub there's a *Revert* button on the merged pull request. It creates a new branch and pull request with the revert commit, which goes through the same checks. From the command line it's `git revert <sha>` on a branch from `main`. If the change came in as a merge commit, it's `git revert -m 1 <merge-sha>`, telling Git to keep the `main` side.

I wouldn't use `git reset --hard` and force-push. Teammates have already pulled that commit, so rewriting `main` breaks their clones and, with branch protection, usually isn't even allowed.

Once the revert is merged and the build is green, I'd fix the bug on my branch. Because Git now considers the original commits already merged, I may have to revert the revert before re-opening the change, or cherry-pick the fixed commits onto a fresh branch.”

</details>

## How it works and why

**Revert adds; reset rewrites.** The Git documentation describes `git revert` as recording *new* commits that reverse the effect of earlier ones. History keeps both the bad commit and its undo. `git reset --hard <earlier>` moves the branch pointer backwards. On a shared branch, that commit still exists in everyone's clone. Their next push either fails or quietly re-introduces it, and to publish the reset you must force-push, which branch protection normally blocks.

| | `git revert` | `git reset` + force-push |
| --- | --- | --- |
| History | Adds an “undo” commit | Removes commits from the branch |
| Safe on shared branches | Yes | No: breaks others' clones |
| Works with branch protection | Yes, via a pull request | Usually blocked |
| Audit trail | Clear: what broke and when it was undone | Lost |

**Reverting a merge commit.** A merge commit has two parents, so “undo this commit” is ambiguous: undo relative to which parent? `-m 1` says parent 1 (the branch you merged *into*, normally `main`) is the mainline. Git reverses everything the other side brought in. The docs warn that reverting a merge declares you will never want those tree changes. Later merges bring in only commits that aren't already ancestors, so re-merging the same branch after a fix brings only the *new* commits. That is why you **revert the revert** (restoring the original change) and then add the fix on top.

**Squash or rebase merges.** If the pull request was squash-merged, there's a single ordinary commit, and a plain `git revert <sha>` works.

**Fix forward or revert?** Revert when the cause or the fix isn't obvious within minutes, because the team is blocked. Fix forward only when the fix is tiny, certain, and faster than a revert through CI.

Read the timeline left to right. The red commit broke the build. The green revert commit restores the previous content without removing history. The re-land happens later, after the fix.

```mermaid
gitGraph
  commit id: "A green"
  commit id: "B green"
  branch feature
  commit id: "F1"
  commit id: "F2 bug"
  checkout main
  merge feature id: "M red build" type: REVERSE
  commit id: "R revert M (-m 1)" type: HIGHLIGHT
  commit id: "R2 revert R, plus fix" type: NORMAL
```

## Worked example

**Assumptions:** Git 2.23+, Bash, a protected `main`, and the bad change merged with a merge commit. SHAs and output are illustrative.

```bash
git switch main && git pull --ff-only
git log --oneline --first-parent -3
# 4d1c9e2 Merge pull request #812 from you/feature-x     <- the breaking merge
# 9a8b7c6 Merge pull request #811 ...
git cat-file -p 4d1c9e2 | grep ^parent
# parent 9a8b7c6...      <- parent 1: main before the merge
# parent e3f4a5b...      <- parent 2: tip of feature-x

git switch -c revert-pr-812
git revert -m 1 4d1c9e2 --no-edit
git show --stat HEAD     # files from feature-x restored to their pre-merge state
git push -u origin revert-pr-812     # open a PR; CI must pass; merge it
```

On GitHub you can instead press **Revert** on PR #812. It creates the revert branch and pull request for you.

**Verify:** CI on `main` is green, and `git diff 9a8b7c6 HEAD` on the new `main` shows only the changes merged *after* #812, if any.

**Re-land later:**

```bash
git switch -c reland-feature-x origin/main
git revert <sha-of-the-revert-commit> --no-edit    # restores feature-x's changes
# ...apply the actual fix, commit, push, open a PR
```

**What can go wrong:** reverting with the wrong parent (`-m 2`) undoes everything `main` had *except* the feature, which is the opposite of what you want. Always check which parent is `main` with `git cat-file -p` or `git log --graph`.

## What changes if…

**Follow-up:** “The broken commit also contained a real API key, accidentally committed. Is reverting enough?”

<details>
<summary>Worked answer</summary>

No. A revert removes the key from the *current* files, but it is still in history, in every clone, and possibly in CI logs, forks and caches. Treat it as a credential leak:
1. **Revoke or rotate the key immediately** at the provider. This is the only step that actually stops misuse.
2. Check the provider's logs for use of the key since it was pushed.
3. Then decide with the security team whether to rewrite history, coordinating with everyone who has cloned. GitHub's guidance covers this, including contacting support for cached views.
4. Enable secret scanning and push protection to stop it happening again.

**Common mistake:** spending the first hour rewriting Git history while the key stays valid. History rewriting is cleanup. Rotation is the fix.

</details>

## Practice and references

**Exercise:** In a scratch repository, create a feature branch with two commits, merge it with `git merge --no-ff`, then revert the merge with `-m 1`. Now add a third commit on the feature branch and merge it again. Which changes appear on `main`?

<details>
<summary>Answer key</summary>

Only the third commit's changes appear. The first two commits are already ancestors of `main`, and the revert removed their content, so Git doesn't re-apply them. To get them back, revert the revert commit first, then merge. This is exactly the behaviour the `git revert` documentation warns about.

</details>

**References**

- Official: [git-revert documentation](https://git-scm.com/docs/git-revert) — Reading goal: read the `-m` option and the warning about reverting merges.
- Official: [GitHub Docs — Reverting a pull request](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/incorporating-changes-from-a-pull-request/reverting-a-pull-request) — Reading goal: see what the Revert button creates and its limitations.
- Study: [Pro Git — Undoing Things](https://git-scm.com/book/en/v2/Git-Basics-Undoing-Things) — Reading goal: contrast amending, restoring and resetting with reverting shared history.

**Related:** [F-001 what a merge leaves in history](F-001-merge-vs-squash-on-github.md) · [F-002 cherry-pick a release fix](F-002-cherry-pick-a-release-fix.md)
