# F-001 · What a GitHub merge leaves in history

> “I’ve approved your pull request. Walk me through what happens when you merge it on GitHub. What would I see in the commit history if you chose squash instead?”

**ID:** F-001 · **Band:** Foundations · **Technology:** Git and GitHub · **Style:** Concept · **Roles:** DevOps · **Domains:** Architecture, Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You separate **GitHub policy** (approvals, required status checks, branch rules, who may press the button) from the **Git operation** that actually changes the branch.
- You can draw the three resulting histories: a merge commit with two parents, one new squash commit, or re-created commits from rebase. You know which ones keep the original commit IDs (SHAs).
- You can name a practical consequence of each choice, such as squash making `git revert` of the whole feature easy, or squash causing repeated conflicts when someone keeps working on an already-squashed branch.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Pressing merge first runs GitHub's policy checks. GitHub confirms that the pull request (PR) has the required approvals, that required status checks such as CI are green, and that branch rules allow me to merge. Only then does a Git operation happen on the base branch, say `main`.

With the *Create a merge commit* option, GitHub makes a new commit with two parents: the old tip of `main` and the tip of my branch. All my original commits keep their SHAs and show up in history, joined by that merge commit.

If you chose *Squash and merge*, GitHub would take the combined change of all my commits and write one brand-new commit on top of `main`, with one parent. History on `main` shows a single commit, usually titled after the PR. My individual commits are not on `main`. That makes the feature easy to revert as one unit, but if I keep working on the same branch, my old commits look new to Git and can conflict again.

The third option, *Rebase and merge*, replays each of my commits onto `main` as new commits with new SHAs, so the history is linear and has no merge commit.”

</details>

## How it works and why

Start with the two layers, because confusing them is the most common gap at this level.

**Layer 1: GitHub policy.** A pull request is a GitHub feature, not a Git feature. Git itself has no idea what an approval is. When you press the merge button, GitHub evaluates the repository's rules. These include required reviews, required status checks, whether the branch must be up to date with the base, and which merge methods the repository allows. A repository owner can disable any of the three methods. If a rule fails, nothing happens to the branch.

**Layer 2: the Git operation.** Once policy passes, GitHub performs one of three operations on the base branch on its own servers. You then fetch the result like any other change.

1. **Create a merge commit.** GitHub documents that this uses the `--no-ff` (no fast-forward) behaviour. It always creates a merge commit, even if `main` has not moved since you branched. The merge commit has two parents. Your original commits keep their SHAs. `git log --first-parent main` shows one entry per merged PR. Plain `git log` shows every commit you made, including “fix typo” commits.
2. **Squash and merge.** GitHub combines the net change of every commit in the PR into **one new commit** whose single parent is the current tip of `main`. The commit message defaults to something derived from the PR (configurable by the repository). Because the commit is new, its SHA does not match anything on your branch. Git therefore does not consider your branch “merged” in the ancestry sense. That is why GitHub warns that squash merging works best for short-lived branches. If you keep committing to the same branch and open a second PR, the old commits are still on your branch and can conflict again.
3. **Rebase and merge.** Each commit from the PR is replayed onto `main` individually, with no merge commit. GitHub states that it always updates the committer information and creates new SHAs, so even this “linear” option does not preserve your original commit IDs.

**Why the choice matters operationally.**

| Concern | Merge commit | Squash | Rebase |
| --- | --- | --- | --- |
| Revert an entire feature | `git revert -m 1 <merge>` (must pick the parent) | `git revert <sha>`: one commit | Revert each commit, or a range |
| `git bisect` granularity | Fine-grained, but includes broken work-in-progress commits | One commit per PR: coarse but every commit passed CI | Fine-grained; each commit may not have been tested alone |
| Original SHAs on `main` | Kept | Lost | Lost (new SHAs) |
| Readability of `main` | Noisy unless you use `--first-parent` | One line per PR | Linear, but many lines |

There is no universally right answer. Teams that want “one PR = one revertable unit” often choose squash. Teams that value each commit as a reviewed story choose merge commits. The consequence of a wrong choice is usually friction rather than an outage. Examples are painful reverts, confusing bisects, or repeated conflicts on long-lived branches.

The diagram below shows where policy ends and Git begins. Read it top to bottom. Amber boxes are GitHub policy decisions, the blue box is the Git operation, and the red box is the stop when policy fails.

```mermaid
flowchart TD
  PR["Pull request approved"] -->|Press merge| Rules{"Branch rules pass?<br/>reviews, status checks, allowed method"}
  Rules -->|No| Blocked["Merge blocked<br/>main unchanged"]
  Rules -->|Yes| Method{"Merge method chosen"}
  Method -->|Create a merge commit| M["New commit with two parents<br/>original SHAs kept"]
  Method -->|Squash and merge| S["One new commit, one parent<br/>branch commits not on main"]
  Method -->|Rebase and merge| R["Each commit replayed<br/>new SHAs, no merge commit"]
  classDef policy fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef git fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class PR,Rules,Method policy
  class M,S,R git
  class Blocked stop
```

## Worked example

Assume `main` has commits `A` and `B`. You branched from `A` and made `C1` (“add endpoint”) and `C2` (“fix typo”). Someone else merged `B` meanwhile.

**Merge commit.** `main` gains a merge commit `M` whose parents are `B` and `C2`. Your `C1` and `C2` are still there with their original SHAs.

```mermaid
gitGraph
  commit id: "A"
  branch feature
  checkout feature
  commit id: "C1 add endpoint"
  commit id: "C2 fix typo"
  checkout main
  commit id: "B"
  merge feature id: "M merge PR #42"
```

**Squash and merge.** `main` gains one commit `S` containing the C1+C2 change. The `feature` branch still exists separately, but nothing on `main` points to `C1` or `C2`.

```mermaid
gitGraph
  commit id: "A"
  commit id: "B"
  commit id: "S add endpoint (#42)"
```

You can confirm what happened from a local clone. Output below is illustrative.

```bash
git fetch origin
git log --oneline --graph origin/main -5
# * 9f3c2e1 (origin/main) Add endpoint (#42)        <- squash: one commit, one parent
# * 51ab7d0 B
# * 0c1d2e3 A
git cat-file -p 9f3c2e1 | grep ^parent
# parent 51ab7d0...                                 <- exactly one parent line
git branch -r --merged origin/main | grep feature  # prints nothing: Git does not see feature as merged
```

With a merge commit, `git cat-file -p <merge-sha> | grep ^parent` prints **two** parent lines, and `git branch -r --merged origin/main` lists the feature branch.

**What success looks like:** you can predict the parent count and whether `--merged` lists the branch before running the commands.

## What changes if…

**Follow-up:** “Two days later the feature breaks production. How do you back it out under each merge method?”

<details>
<summary>Worked answer</summary>

Use `git revert`, not `reset`, because `main` is shared and other people have pulled it. Revert adds a new commit that undoes the change, and history stays intact. Open the revert as its own PR so the same checks run.

- **Squash:** `git revert <S>` undoes the whole feature in one commit. This is the easiest case.
- **Merge commit:** `git revert -m 1 <M>` tells Git to keep parent 1 (the `main` side) and undo what the feature brought in. If you forget `-m`, Git refuses, because a merge has two possible “before” states.
- **Rebase:** revert each replayed commit, newest first, or use `git revert <first>^..<last>`.

**Common mistake:** running `git reset --hard <before>` and force-pushing `main`. This rewrites shared history. It breaks everyone's clones and usually violates branch protection. Even when force-push is allowed, it also hides the incident from the audit trail. The correction is to revert through a PR. If the merge commit was reverted and you later want to re-merge the fixed feature, you may need to *revert the revert*. Git otherwise considers those original commits already merged.

</details>

## Practice and references

**Exercise:** In a throwaway local repository, create `A`, branch `feature`, add two commits, add `B` on `main`, then merge `feature` into `main` twice in separate clones. Use `git merge --no-ff feature` in one clone and `git merge --squash feature && git commit` in the other. Compare `git log --graph --oneline` and the parent lines.

<details>
<summary>Answer key</summary>

The `--no-ff` clone shows a merge commit with two `parent` lines, and `git branch --merged` lists `feature`. The squash clone shows one new commit with one parent. `git branch --merged` does not list `feature`, and `git branch -d feature` refuses to delete it as unmerged. You need `-D`, which is exactly the signal GitHub's long-running-branch warning describes.

</details>

**References**

- Official: [GitHub Docs — Pull request merges](https://docs.github.com/en/pull-requests/reference/pull-request-merges) — Reading goal: confirm which Git behaviour each button uses and the warning about squash-merging long-running branches.
- Official: [git-merge documentation](https://git-scm.com/docs/git-merge) — Reading goal: read the `--no-ff` and `--squash` options and how a true merge records parents.
- Study: [Pro Git — Basic Branching and Merging](https://git-scm.com/book/en/v2/Git-Branching-Basic-Branching-and-Merging) — Reading goal: draw fast-forward versus three-way merges yourself before reading the diagrams.

**Related:** [F-002 cherry-pick a single fix](F-002-cherry-pick-a-release-fix.md) · [F-012 undo a broken commit on main](F-012-revert-a-broken-commit-on-main.md)
