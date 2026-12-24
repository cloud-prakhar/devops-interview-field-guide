# Practitioner mock interview · Round 3

A 45-minute round for candidates with 2–5 years of experience. It's all Docker: reviewing a Dockerfile, fixing a Compose stack, a restart loop and the path from commit to registry.

[← Mock interviews](README.md) · [Home](../README.md) · [Practitioner questions](../questions/02-practitioner/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–10 min | [P-051 · Review this Dockerfile before it goes to production](../questions/02-practitioner/P-051-docker-production-ready-dockerfile-review.md) | Hands-on |
| 10–21 min | [P-053 · The Compose stack works on the second try](../questions/02-practitioner/P-053-docker-compose-multi-container-startup.md) | Hands-on |
| 21–32 min | [P-054 · A container keeps restarting on one host](../questions/02-practitioner/P-054-docker-container-restart-loop.md) | Incident |
| 32–43 min | [P-055 · Design the image pipeline from commit to private registry](../questions/02-practitioner/P-055-docker-image-pipeline-private-registry.md) | Architecture |
| 43–45 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After P-051:** “Security says a fix for the base image was published last week. Your nightly build uses `--pull --no-cache`, but the fix still isn't in your image. Why?”

<details>
<summary>Answer</summary>

Most likely the base is pinned by digest: `FROM python:3.13-slim@sha256:…`. A digest always means the same image, so `--pull` has nothing newer to fetch.
- **Confirm:** compare the pinned digest with the tag's current one, using `docker buildx imagetools inspect python:3.13-slim`.
- **Fix now:** update the digest, build, test and deploy.
- **Fix the process:** let a bot open a pull request when the digest changes. Keep the pin, because it makes builds repeatable.

</details>

**After P-053:** “You fix a bug in the API, run `docker compose up -d`, and still see the old behaviour. What did you forget?”

<details>
<summary>Answer</summary>

`up` builds an image only if it doesn't exist yet. It found the old one and kept the container.
- **Fix:** `docker compose up -d --build`.
- `docker compose restart` wouldn't help either: it restarts the same containers and ignores changes to the Compose file.
- **Confirm:** compare the image IDs with `docker compose images` before and after, or show the version on a health page.

</details>

**After P-054:** “On another host, a container looks fine, `Up 20 seconds`, every time someone checks. Users see short outages. How would you catch this across fifty hosts?”

<details>
<summary>Answer</summary>

It's a slow restart loop. Because it runs longer than 10 seconds each time, the restart delay resets and it nearly always shows as `Up`.
- **On the host:** `RestartCount` and `StartedAt` from `docker inspect`, or `docker events --filter event=die`.
- **Across the fleet:** collect container `die` events or uptime, and alert on the *number* of restarts in a period, not on the current state.
- **From the user's side:** an external check on the service, which notices whatever the cause is.
- `RestartCount` starts again from zero when the container is recreated, so it doesn't replace collected history.

</details>

**After P-055:** “An auditor rebuilds last month's commit and gets a different digest from the one in production. They ask if the image was tampered with. What do you say?”

<details>
<summary>Answer</summary>

A different digest doesn't prove tampering. Most builds aren't identical byte for byte: file timestamps, a moved base tag or newer packages all change the hash.
- **The right evidence** is the record of the original build: the digest the pipeline pushed, compared with the digest that's running.
- **Provenance and a signature** on that digest show which workflow and commit made it.
- **Making it easier next time:** pin the base and the dependencies. Reproducible builds are possible, but take deliberate work.
- If the *running* digest isn't in the pipeline's records, treat it as a real incident.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Orders problems by risk, proves the cause with a command, fixes the process as well as the instance, and explains tags, digests and caching correctly |
| 2 — Acceptable | Correct fixes, but in no clear order or without a way to verify them |
| 1 — Concern | Goes back to root or `latest` to make it work, adds a `sleep`, or treats exit code 137 as proof of a memory problem |

Also note:
- **Precision:** does the candidate say which field or event proves the point?
- **Reproducibility:** do they know what makes two builds different?
- **Recovery:** do they restore service before finishing the investigation?

A strong Practitioner candidate leaves the system easier to diagnose next time, not only working.
