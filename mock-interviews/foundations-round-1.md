# Foundations mock interview · Round 1

A 45-minute round for candidates with 0–2 years of experience. It uses four published questions, one of each style the band leans on, plus a follow-up for each.

[← Mock interviews](README.md) · [Home](../README.md) · [Foundations questions](../questions/01-foundations/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–10 min | [F-005 · The new web server on EC2 times out](../questions/01-foundations/F-005-web-server-unreachable-on-ec2.md) | Incident |
| 10–20 min | [F-001 · What a GitHub merge leaves in history](../questions/01-foundations/F-001-merge-vs-squash-on-github.md) | Concept |
| 20–30 min | [F-006 · Replace access keys with an instance role](../questions/01-foundations/F-006-instance-role-instead-of-access-keys.md) | Hands-on |
| 30–42 min | [F-011 · Well-Architected review of a one-server website](../questions/01-foundations/F-011-well-architected-review-single-ec2-site.md) | Architecture |
| 42–45 min | Candidate's questions, then the interviewer notes scores | — |

The interviewer reads the spoken question from each article (the quoted block at the top) and then the follow-up below. Don't show the candidate the article.

## Follow-ups

**After F-005:** “You fixed the security group and the page loads by IP address, but `http://shop.example.com` still times out. What now?”

<details>
<summary>Answer</summary>

The server path works, so the problem is in the name. Check what the name resolves to (`dig shop.example.com`) and compare it with the instance's current public IP. A common cause is that the instance was stopped and started, so it got a new public IPv4 address while DNS still points at the old one. Fix: use an Elastic IP or, better, put a load balancer in front and point DNS at it. Also check the record's TTL, which decides how long clients keep the old answer.

</details>

**After F-001:** “Your team squash-merges. A reviewer asks you to find which pull request introduced a bug. How does squash help or hurt?”

<details>
<summary>Answer</summary>

It helps: each pull request is a single commit on `main`, usually with the PR number in the message, so `git log` or `git bisect` lands directly on one PR. It hurts if you need the individual steps inside that PR: they're not on `main`, so you look at the PR's commit list on GitHub (or the branch, if it still exists).

</details>

**After F-006:** “After attaching the role, the script still uses the old key. Why, and how do you prove which identity it uses?”

<details>
<summary>Answer</summary>

The AWS SDKs and CLI search for credentials in an order, and a credentials file (or environment variables) is found before the instance role. Remove the key from `~/.aws/credentials` and any `AWS_ACCESS_KEY_ID` variables. Prove the identity with `aws sts get-caller-identity`: the ARN should show the assumed role, not the IAM user. Then deactivate the old key and delete it once nothing has used it.

</details>

**After F-011:** “The client can afford only one improvement this month. Which do you pick and why?”

<details>
<summary>Answer</summary>

Take the one with the biggest risk reduction for the money. Usually that is **tested backups**, because losing data is unrecoverable while most other failures are recoverable. Close SSH to the world too, since that change is free and takes minutes. A good answer names the risk, the cost, and how you'll prove it (a restore test with a timed record), not just the feature.

</details>

## Evaluation criteria

Score each question 1–3 and write one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Works in a clear order (closest cause first), names the exact setting or command, explains *why* it works, and proves the fix |
| 2 — Acceptable | Reaches the right answer but jumps around, or skips the proof step |
| 1 — Concern | Guesses, changes several things at once, or can't explain the mechanism |

Across the round, also note:
- **Communication:** thinks aloud, asks a clarifying question when the problem is ambiguous.
- **Safety:** prefers read-only checks first, avoids opening ports or permissions wider than needed.
- **Honesty:** says “I'd check the docs for…” instead of inventing a detail.

A strong Foundations candidate scores mostly 2s and 3s and is never “1” on safety.
