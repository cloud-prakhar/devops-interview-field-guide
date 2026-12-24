# Senior mock interview · Round 3

A 50-minute round for candidates with 5–8 years of experience. It's all Docker: hardening a risky host, two network failures, a saturated host and a design that survives losing one.

[← Mock interviews](README.md) · [Home](../README.md) · [Senior questions](../questions/03-senior/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–11 min | [S-052 · A container runs privileged with the Docker socket mounted: harden it](../questions/03-senior/S-052-docker-container-hardening-socket-and-root.md) | Hands-on |
| 11–22 min | [S-053 · Health checks pass, but the proxy returns 502 and large uploads hang](../questions/03-senior/S-053-docker-dns-and-mtu-failures.md) | Incident |
| 22–33 min | [S-054 · The Docker host is slow and its disk is 96% full](../questions/03-senior/S-054-docker-host-disk-cpu-memory-saturation.md) | Incident |
| 33–46 min | [S-055 · Design a containerised application that survives a host failure and a deploy](../questions/03-senior/S-055-docker-reliable-application-architecture.md) | Architecture |
| 46–50 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After S-052:** “With a read-only filesystem, one application fails because it writes to several places nobody can name. The team wants the setting removed. How do you find out what it needs?”

<details>
<summary>Answer</summary>

Measure it instead of guessing:
- Run it in staging with a writable filesystem, use it fully, then read `docker diff <name>`. It lists every path that was added or changed.
- **Sort the paths:** temporary files go to `tmpfs`, real data to a volume, and compiled caches are created at build time or turned off.
- **Give each `tmpfs` a size.** Its contents use memory and count towards the container's memory limit.
- Run the tests again with `--read-only`. If one path really can't be solved, record an exception for that service, and keep the other controls.

</details>

**After S-053:** “You set `"mtu": 1400` in `daemon.json` and restart Docker. The Compose application still hangs on large uploads. Why?”

<details>
<summary>Answer</summary>

That setting applies to the *default* bridge. Compose creates its own network for each project, which doesn't use it.
- **Fix in the Compose file:** set `driver_opts` with `com.docker.network.driver.mtu: "1400"` on the network.
- **Recreate the network:** options are fixed at creation, so `docker compose down`, then `up`. Plan for the short outage, and don't use `-v`.
- **Confirm:** `cat /sys/class/net/eth0/mtu` in the container, then repeat the large upload.
- And still ask for the blocked ICMP messages to be allowed, since that's the underlying defect.

</details>

**After S-054:** “In a hurry, a colleague deleted the biggest container log with `rm` instead of truncating it. `df` still shows 96%. What now?”

<details>
<summary>Answer</summary>

The Docker daemon still has the file open, so the kernel keeps its blocks until the file is closed. `du` no longer sees it, but `df` does.
- **Confirm:** `sudo lsof +L1` lists deleted files that are still open.
- **Free the space:** restart that container, so its log is closed and reopened. If that isn't possible, truncate it through `/proc/<daemon PID>/fd/<number>`.
- **Don't restart the daemon as a first step.** Without `live-restore`, that stops every container on the host.
- Then set log rotation and recreate the container, so it doesn't fill up again.

</details>

**After S-055:** “Autoscaling takes the API from 4 to 12 copies at peak, and the database starts refusing connections. The new design made things worse. What did it miss?”

<details>
<summary>Answer</summary>

Every copy has its own connection pool, so the total is copies × pool size. With a pool of 20, 4 copies use up to 80 connections and 12 use up to 240.
- **Now:** limit the maximum number of copies, or reduce the pool size.
- **Calculate it:** maximum copies × pool size, plus workers and administrators, has to stay below the database's limit. Include the extra copies during a rollout.
- **For the long term:** a connection pooler between the API and the database, and a scaling limit based on what the *database* can carry.
- Load-test the maximum scale, not only the normal one. Scaling a stateless part always moves the pressure to the shared one.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Separates independent problems, reasons from the mechanism, limits the blast radius, and gives numbers for capacity and trade-offs |
| 2 — Acceptable | Finds the causes, but fixes only the symptom or gives no numbers |
| 1 — Concern | Prunes volumes, removes security controls to make something work, or relies on a restart policy for a host failure |

Also note:
- **Isolation of causes:** does the candidate avoid one theory for two symptoms?
- **Side effects:** do they say what each fix could break, and who's affected?
- **Proof:** do they test the failure on purpose, such as stopping a container under load?

A strong Senior candidate knows which kernel feature or default is behind each symptom, and designs so that it can't surprise the team again.
