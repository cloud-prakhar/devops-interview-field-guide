# P-009 · Find the commit that broke it with `git bisect`

> “A report endpoint got ten times slower somewhere in the last 400 commits. Nobody knows which change did it. How would you find the exact commit?”

**ID:** P-009 · **Band:** Practitioner · **Technology:** Git and GitHub · **Style:** Hands-on · **Roles:** DevOps, SRE · **Domains:** Performance, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You use `git bisect` as a **binary search** between a known-good and a known-bad commit. 400 commits take about **9** test runs, not 400.
- You **automate** the test with `git bisect run` and a script whose exit code means good (0), bad (1–127 except 125) or **skip (125)** for commits that can't be tested.
- You make the test **reliable** for a performance problem: fixed input, warm-up, a threshold with margin and repeated measurements. You know how merge commits and flaky builds affect the result.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd use `git bisect`. It does a binary search through history, so for 400 commits I need around nine tests.

First I'd confirm a good commit, say last month's release tag, where the endpoint takes about 200 milliseconds. Then I'd confirm `main` is bad at about 2 seconds.

I'd write a small script that builds the app, starts it with a fixed test dataset, calls the endpoint a few times after a warm-up, and takes the median. It exits 0 if the median is under, say, 600 milliseconds, between the good and bad values with margin. It exits 1 if it's over. It exits 125 if the build fails for an unrelated reason, so bisect skips that commit instead of blaming it.

Then `git bisect start main v2.14.0` and `git bisect run ./perf-check.sh`. Git checks out the midpoint, runs the script, and halves the range each time until it prints the first bad commit.

I'd verify by testing that commit and its parent by hand, then `git bisect reset` to go back to where I was. Then I'd read the diff. The culprit might be an innocent-looking change, like an ORM query that now loads relations one by one.”

</details>

## How it works and why

**Binary search over history.** You give bisect one *bad* and one or more *good* commits. It checks out a commit roughly halfway between them. You (or a script) mark it good or bad, and the range halves. The number of steps is about log₂(N): 400 → ~9, 10,000 → ~14. Git's documentation describes it as using a binary search to find the commit that introduced a bug, and supports any “old/new” property, not just bugs. Terms such as `--term-old=fast --term-new=slow` make performance bisects read naturally.

**Automating with `git bisect run`.** The documented exit-code contract:

| Exit code | Meaning |
| --- | --- |
| 0 | Current commit is good (old) |
| 1–127 except 125 | Current commit is bad (new) |
| **125** | Can't test this commit, so skip it |
| Anything else, such as 128+ | Abort the bisect |

Use 125 when a commit doesn't build or needs a migration your script can't run. Bisect then tries a neighbour. If too many commits are skipped next to each other, bisect may report a *range* of possible first-bad commits instead of one.

**Making a performance test trustworthy.** Timing tests are noisy. A flaky “bad” at the wrong step sends the search down the wrong half, and the error isn't recoverable without starting over.
- Use a **fixed dataset** and the same machine.
- **Warm up** (JIT, caches, connection pools), then take the **median of several runs**.
- Put the threshold **between** the good and bad values with clear margin: 200 ms vs 2,000 ms → 600 ms.
- Keep everything outside the repository constant. Script the setup so every commit gets an identical environment.

**Merge commits.** In a history full of merges, bisect may land on commits inside feature branches that never ran alone on `main`. `git bisect start --first-parent` follows only the first-parent chain (merges into `main`), which identifies *which merged pull request* introduced the problem. You can then bisect inside that branch if needed.

Read the diagram top to bottom: each step halves the range. Green commits are good, red are bad, and the amber box is the answer bisect converges on.

```mermaid
flowchart TD
  R0["Range: 400 commits between v2.14.0 good and main bad"] -->|"Test midpoint #200: 1,950 ms"| R1["Bad: first-bad is in #1-200"]
  R1 -->|"Test #100: 210 ms"| R2["Good: first-bad is in #101-200"]
  R2 -->|"Test #150: 2,010 ms"| R3["Bad: first-bad is in #101-150"]
  R3 -->|"... 6 more halvings"| Found["First bad commit: #137<br/>'Use lazy loading for report rows'"]
  classDef range fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef found fill:#fef3c7,stroke:#d97706,color:#78350f
  class R0 range
  class R1,R3 bad
  class R2 good
  class Found found
```

## Worked example

**Assumptions:** a Python web app, Bash, `curl`, and Git 2.30+. The check script lives *outside* the repository so it doesn't change between commits. Output is illustrative.

```bash
#!/usr/bin/env bash
# ~/perf-check.sh — exit 0 if fast, 1 if slow, 125 if this commit cannot be tested
set -u
cd "$(git rev-parse --show-toplevel)"
python -m pip install -q -r requirements.txt >/dev/null 2>&1 || exit 125   # unrelated build break: skip
python -m app.server --port 8099 --data tests/fixtures/report-10k.json >/tmp/app.log 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT
for i in $(seq 1 30); do curl -sf localhost:8099/healthz >/dev/null && break; sleep 1; done
curl -sf localhost:8099/healthz >/dev/null || exit 125                       # did not start: skip
for i in 1 2 3; do curl -s -o /dev/null localhost:8099/reports/monthly; done # warm-up
times=$(for i in 1 2 3 4 5; do curl -s -o /dev/null -w '%{time_total}\n' localhost:8099/reports/monthly; done)
median_ms=$(printf '%s\n' $times | sort -n | sed -n 3p | awk '{printf "%d", $1*1000}')
echo "median ${median_ms} ms" >&2
[ "$median_ms" -lt 600 ] && exit 0 || exit 1
```

```bash
chmod +x ~/perf-check.sh
git bisect start --term-old=fast --term-new=slow
git bisect slow main
git bisect fast v2.14.0
git bisect run ~/perf-check.sh
# ... median 1950 ms / median 210 ms / ... (about 9 steps)
# 4be81c2 is the first slow commit
# commit 4be81c2  Use lazy loading for report rows
git bisect log > ~/bisect-report.log    # keep the evidence for the ticket
git bisect reset                        # return to the branch you started on
```

**Verify:** check out `4be81c2^` and `4be81c2` and run the script on each by hand: fast then slow. Read the diff. A lazy-loading change that issues one query per row (the “N+1 queries” pattern) explains a 10× slowdown.

**What can go wrong:** the script reads a config file or dataset that changed in the middle of the range, so you measure the data, not the code. Keep fixtures outside the repository, or pin them by path to a fixed copy.

## What changes if…

**Follow-up:** “Halfway through, three commits in a row fail to build, and bisect says the first bad commit could be any of them. What now?”

<details>
<summary>Worked answer</summary>

Skipped commits leave bisect unable to choose between them, so it reports the candidates. Options:
1. Make those commits testable. Often the build break is a dependency pin you can patch in the script, for example by installing a known-good version before running.
2. Test the candidates manually, applying the later build fix with `git cherry-pick -n` on top of each, then reset.
3. Use `--first-parent` to find the responsible *merged pull request*, then read that PR's combined diff. With only three candidates, a code review often finds the cause faster than more bisecting.

**Common mistake:** returning `1` (bad) for build failures. Bisect then believes the bug was introduced at the first broken build and confidently names the wrong commit. Always map “can't test” to 125.

</details>

## Practice and references

**Exercise:** Create a scratch repository with 64 commits where commit 41 introduces a bug: a script prints `BUG` when a file contains a certain line. Write a one-line test and use `git bisect run`. How many steps should it take?

<details>
<summary>Answer key</summary>

About log₂(64) = 6 steps. A test such as `! grep -q 'bad line' app.txt` exits 0 when the line is absent (good) and 1 when present (bad). Bisect prints commit 41 as the first bad commit. If it takes many more steps, check that you marked the right endpoints and that your test isn't flaky.

</details>

**References**

- Official: [git-bisect documentation](https://git-scm.com/docs/git-bisect) — Reading goal: learn `bisect run` exit codes (including 125), alternate terms and `--first-parent`.
- Study: [Pro Git — Debugging with Git](https://git-scm.com/book/en/v2/Git-Tools-Debugging-with-Git) — Reading goal: practise `git blame` and binary search together, and when each is faster.

**Related:** [F-012 undo a broken commit on main](../01-foundations/F-012-revert-a-broken-commit-on-main.md) · [P-005 find the slow endpoint](P-005-logs-insights-latency-and-errors.md)
