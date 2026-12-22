# F-013 · Resolve a merge conflict without losing anyone's work

> “You update your feature branch with the latest `main` and Git stops with a conflict in `config/app.yaml`. Show me how you resolve it, and how you'd know you got it right.”

**ID:** F-013 · **Band:** Foundations · **Technology:** Git and GitHub · **Style:** Hands-on · **Roles:** DevOps · **Domains:** Architecture · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You can read the **conflict markers**. Better still, you turn on the `diff3`/`zdiff3` style to see the **common ancestor**, so you understand what *each side changed* rather than picking one side.
- You know the escape hatches (`git merge --abort`, `git rebase --abort`) and the **ours/theirs swap during a rebase**.
- You verify the result: no markers left, the file is still valid, tests pass. You look at the final diff, not just the conflicted lines.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A conflict means both branches changed the same lines since they split, so Git won't guess. I'd run `git status` to see which files are unmerged, then open the file.

Between `<<<<<<<` and `=======` is my side, and between `=======` and `>>>>>>>` is the incoming side. I like `merge.conflictStyle=zdiff3`, because it also shows the original version in a `|||||||` section. Then I can see that, say, I changed the timeout and they renamed the key. The right answer is usually to keep *both* intentions: the new key name with my timeout value.

I edit the file, remove all the markers, check the YAML is still valid, and `git add` it. Then I finish with `git commit` for a merge, or `git rebase --continue` for a rebase.

If it gets confusing, `git merge --abort` or `git rebase --abort` gets me back to before I started. One trap: during a rebase, ‘ours’ means `main` and ‘theirs’ means my commit. That's the opposite of what people expect, so I avoid blanket `--ours` or `--theirs` and resolve by reading.

Finally I run the tests and look at `git diff main...` to check I haven't dropped anyone's change.”

</details>

## How it works and why

**Why conflicts happen.** A merge compares three versions: the **merge base** (the last common ancestor), *your* tip and *their* tip. If only one side changed a region, Git takes that change automatically. If both changed the same region differently, Git writes both versions into the file with markers, marks the path as *unmerged* in the index, and stops.

**Reading markers (`zdiff3` style):**

```text
<<<<<<< HEAD
request_timeout_seconds: 45
||||||| base
timeout: 30
=======
request_timeout_seconds: 30
>>>>>>> main
```

(The text after each marker is a label. It varies with the Git version and operation.)

- **Base:** `timeout: 30`.
- **Your side (HEAD):** you renamed the key *and* changed 30 to 45.
- **Their side (main):** they renamed the key and kept 30.

The intentions don't actually clash: both renamed the key, and only you changed the value. The correct resolution is `request_timeout_seconds: 45`. Without the base section, it looks like a coin toss between 45 and 30. The Git documentation describes `zdiff3` as like `diff3` but with matching lines at the start and end moved out of the conflict region, so hunks are smaller.

**Merge versus rebase, and which side is “ours”:**

| Operation | `--ours` / `HEAD` | `--theirs` | Finish with | Escape |
| --- | --- | --- | --- | --- |
| `git merge main` (on your branch) | Your branch | `main` | `git add`, `git commit` | `git merge --abort` |
| `git rebase main` | `main` (the branch you are rebasing onto) | Your commit being replayed | `git add`, `git rebase --continue` | `git rebase --abort` |

The Git `checkout` documentation notes this swap explicitly. A rebase replays *your* commits onto `main`, so while it runs `HEAD` is the rebuilt `main`-based branch. Blindly running `git checkout --theirs .` during a rebase keeps *your* versions and throws away `main`'s changes.

**Verify semantics, not just syntax.** A clean resolution can still be wrong. For example, both sides add an entry to a list and you keep only one. Check:
- no markers remain: `git diff --check` flags leftover markers;
- the file parses: YAML, JSON or code compiles;
- tests pass;
- the final diff against `main` contains only your intended changes.

The flow starts at the blue box and moves down. Amber diamonds are your decisions. The red path is the safe way out if you lose track.

```mermaid
flowchart TD
  Start["git merge main or git rebase main"] -->|"CONFLICT"| Status["git status: list unmerged paths"]
  Status --> Read["Open file, read base, ours, theirs"]
  Read --> Clear{"Both intentions clear?"}
  Clear -->|No| Ask["Ask the other author, or abort"]
  Ask -->|"Abort"| Abort["git merge --abort / git rebase --abort"]
  Clear -->|Yes| Edit["Combine intentions, remove markers"]
  Edit --> Check["git diff --check, parse file, run tests"]
  Check -->|"Pass"| Done["git add; commit or rebase --continue"]
  Check -->|"Fail"| Edit
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef decide fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class Start,Status,Read step
  class Clear decide
  class Edit,Check,Done good
  class Ask,Abort stop
```

## Worked example

**Assumptions:** Git 2.35+ (for `zdiff3`), Bash, Python 3 with PyYAML available for the parse check. Output is illustrative.

```bash
git config --global merge.conflictStyle zdiff3     # one-time setup
git switch feature/timeout && git fetch origin
git merge origin/main
# Auto-merging config/app.yaml
# CONFLICT (content): Merge conflict in config/app.yaml
# Automatic merge failed; fix conflicts and then commit the result.

git status --short
# UU config/app.yaml          <- "UU" = unmerged, both modified

# edit config/app.yaml -> keep "request_timeout_seconds: 45", delete all marker lines

git diff --check                                   # prints nothing if no markers or whitespace errors remain
python3 -c "import yaml,sys; yaml.safe_load(open('config/app.yaml')); print('yaml ok')"
git add config/app.yaml
git commit --no-edit                               # completes the merge commit
pytest -q                                          # or your test command
git diff origin/main...HEAD -- config/app.yaml     # only your intended change vs main
```

**Success looks like:** `git status` is clean, the YAML parses, tests pass, and the three-dot diff shows only `30 → 45` relative to `main`.

**What can go wrong:** a file with conflicts in several places. Search for every `<<<<<<<`, not just the first. `git diff --check` and a CI step that greps for markers are cheap safety nets.

## What changes if…

**Follow-up:** “The conflict is in `package-lock.json`, thousands of lines. Do you hand-edit it?”

<details>
<summary>Worked answer</summary>

No. Lock files are generated, so regenerate rather than merge them by hand. Resolve `package.json` first, keeping both sides' dependency changes. Take one side's lock file as a starting point, for example `git checkout --theirs package-lock.json` during a merge (remember the swap during a rebase). Then run `npm install` to regenerate a lock file consistent with the merged `package.json`. Run the tests and commit. The same applies to `poetry.lock` and `.terraform.lock.hcl` (`terraform init -upgrade` only if you intend upgrades).

**Common mistake:** keeping one side's lock file unchanged without regenerating. The lock file and the manifest then disagree, and CI either fails or installs versions nobody reviewed.

</details>

## Practice and references

**Exercise:** Create a scratch repository. Commit `timeout: 30`. On branch `a`, change it to `request_timeout_seconds: 30`. On branch `b`, change it to `timeout: 60`. Merge `a` into `b` with `zdiff3` on. What's the correct resolution, and why?

<details>
<summary>Answer key</summary>

The base is `timeout: 30`. Branch `a` renamed the key and kept the value. Branch `b` kept the key and changed the value. Combining both intentions gives `request_timeout_seconds: 60`. Choosing either side whole would lose one person's change, and the base section is what makes that visible.

</details>

**References**

- Official: [git-merge documentation](https://git-scm.com/docs/git-merge) — Reading goal: read how conflicts are presented, the `diff3`/`zdiff3` styles and `--abort`.
- Official: [git-checkout documentation](https://git-scm.com/docs/git-checkout) — Reading goal: find the note that `--ours` and `--theirs` appear swapped during a rebase.
- Study: [Pro Git — Advanced Merging](https://git-scm.com/book/en/v2/Git-Tools-Advanced-Merging) — Reading goal: practise conflict inspection with `git diff`, `git log --merge` and `git checkout --conflict`.

**Related:** [F-001 what a merge leaves in history](F-001-merge-vs-squash-on-github.md) · [F-012 undo a broken commit on main](F-012-revert-a-broken-commit-on-main.md)
