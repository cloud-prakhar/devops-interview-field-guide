# P-051 · Review this Dockerfile before it goes to production

> “A developer opens a pull request with this six-line Dockerfile for a Flask API: `FROM python:latest`, copy everything, `pip install`, an `ENV` with the database password, and `CMD gunicorn …`. It works on their machine. What do you ask them to change before it runs in production, in what order, and how do you prove the new one is better?”

**ID:** P-051 · **Band:** Practitioner · **Technology:** Docker · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Security, Reliability, Performance · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **You prioritise.** The leaked password comes first, then running as root and unpredictable base images, then size and speed.
- **You treat the secret as already leaked** if the image was pushed: rotate it, don't just delete the line.
- **You check how it stops and how it reports health,** not only how it starts.
- **You make builds repeatable:** pinned base, pinned dependencies, a `.dockerignore`.
- **You prove it:** run it read-only, as a non-root user, with no Linux capabilities, and time `docker stop`.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd review it in order of risk.

First, the password in `ENV`. Anyone who can pull the image can read it with `docker inspect`. If it's been pushed anywhere, we rotate it today. After that, the container gets it at run time from a secret store or a mounted file.

Second, it copies everything, with no `.dockerignore`. That pulls in `.env`, `.git` and local clutter, so it may leak more secrets, and it breaks the build cache.

Third, it runs as root. I'd create a user with a fixed numeric ID and switch to it. If someone breaks into the app, they get far less.

Fourth, `python:latest` changes under us. I'd use a specific slim version, and for releases, pin the digest and let a bot propose updates. Dependencies need exact versions too.

Fifth, how it runs. `CMD gunicorn …` in shell form makes a shell process ID 1, so our server may never see SIGTERM. Every deploy then waits 10 seconds and kills requests in flight. I'd use the JSON form. I'd also add a health check that tests the app, not just the process.

Last, size: a multi-stage build that leaves build tools behind.

To prove it, I'd run the new image with a read-only root filesystem, all capabilities dropped and no new privileges. Then I'd check the health status, time the stop, and compare the size and scan results with the old one.”

</details>

## How it works and why

**What's wrong, and what it costs you.**

| Line | Problem | Consequence | Change |
| --- | --- | --- | --- |
| `ENV DB_PASSWORD=…` | Stored in the image's configuration | Anyone who can pull it can read it | Supply it at run time; rotate the old one |
| `COPY . /app` | No `.dockerignore`; copied before the install | Leaks `.env`; every code change reinstalls everything | Copy the requirements first, then only the code |
| `FROM python:latest` | A moving tag | The next build may use a new Python version | `python:3.13-slim`, plus a digest for releases |
| *(no `USER`)* | Runs as root | A break-in has more power, inside and out | A fixed non-root user ID |
| `CMD gunicorn …` | Shell form | SIGTERM isn't handled; requests are cut off | JSON (exec) form |
| *(no health check)* | Only “the process exists” is known | A hung app looks fine | `HEALTHCHECK`, or your orchestrator's probes |

**The order of the lines matters.** Docker reuses a cached layer until an instruction or its input files change. Then that layer and everything after it is rebuilt. Dependencies change rarely and code changes often, so dependencies go first.

**Pinning has two sides.** A digest guarantees the same base every time. But it also freezes known vulnerabilities, so pinning without automated updates is worse than not pinning. Do both.

**What `HEALTHCHECK` does and doesn't do.** Docker runs the command at an interval and marks the container `healthy` or `unhealthy`. Docker Engine on its own doesn't restart an unhealthy container. Compose can wait for health at start-up, and Swarm replaces unhealthy tasks. Kubernetes ignores the instruction and uses its own probes.

The diagram shows the improved build. Build tools and caches stay in the amber stage. Only the green parts ship.

```mermaid
flowchart LR
  RQ["requirements.txt"] -->|"COPY"| B1["build stage<br/>create /venv"]
  B1 -->|"pip install,<br/>cache mount"| B2["/venv with packages"]
  B2 -->|"COPY --from=build"| F["final stage<br/>python:3.13-slim"]
  APP["app.py only"] -->|"COPY"| F
  F -->|"USER 10001,<br/>exec-form CMD"| IMG["orders:good<br/>136 MB"]
  IG[".env, .git"] -.->|"blocked by .dockerignore"| X["never sent to the builder"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef build fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ship fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class RQ,APP src
  class B1,B2 build
  class F,IMG ship
  class IG,X bad
```

## Worked example

Real builds and runs on Docker Engine 29.1.3, with Flask 3.1.2 and Gunicorn 23.0.0.

**The improved Dockerfile:**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim AS build
WORKDIR /app
RUN python -m venv /venv
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    /venv/bin/pip install -r requirements.txt

FROM python:3.13-slim
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app
WORKDIR /app
COPY --from=build /venv /venv
COPY app.py .
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--worker-tmp-dir", "/dev/shm", "app:app"]
```

With a `.dockerignore` containing `.git`, `.env`, `**/__pycache__` and `Dockerfile*`.

**Before and after, measured** (the original, with `python:3.13` in place of `latest`):

| Check | Original | Improved |
| --- | --- | --- |
| Image size | 1.13 GB | 136 MB |
| User | `uid=0(root)` | `uid=10001(app)` |
| Files in `/app` | `.env`, `Dockerfile`, … | `app.py` |
| Password in `docker image inspect` | `DB_PASSWORD=lab-only-not-real` | absent |
| Process ID 1 | `/bin/sh -c gunicorn …` | `gunicorn` itself |
| `docker stop` | 10.4 s, exit 137 | 0.5 s, exit 0 |
| Trivy 0.77.0 findings that day | 3,830 | 223 |

Scanner totals change daily and include many low-risk items. Use them to compare the two images, not as a score.

**Run it with production restrictions:**

```text
$ docker run -d --name o51 --read-only --tmpfs /tmp --cap-drop ALL \
    --security-opt no-new-privileges -p 127.0.0.1:18051:8000 orders:good
$ docker ps --format '{{.Names}} {{.Status}}'
o51 Up 12 seconds (healthy)
$ docker exec o51 touch /app/x
touch: cannot touch '/app/x': Read-only file system
$ docker stop o51 && docker logs o51 | tail -4
[1] [INFO] Handling signal: term
[7] [INFO] Worker exiting (pid: 7)
[8] [INFO] Worker exiting (pid: 8)
[1] [INFO] Shutting down: Master
```

**Automate the easy part.** `docker build --check` exits with an error on the original file, so it can run in continuous integration (CI):

```text
WARNING: SecretsUsedInArgOrEnv
Do not use ARG or ENV instructions for sensitive data (ENV "DB_PASSWORD")
WARNING: JSONArgsRecommended
JSON arguments recommended for CMD to prevent unintended behavior related to OS signals
```

It didn't mention root, the missing `.dockerignore` or `latest`. A linter helps with a review; it doesn't replace one.

## What changes if…

**Follow-up:** “After your change, the container starts in staging, but fails to write its upload files: `Permission denied`. The developer wants to go back to root. What do you do?”

<details>
<summary>Worked answer</summary>

That's a real side effect of my change, so I'd help rather than argue. First find out where it writes:

- **To a mounted volume.** An existing volume may still be owned by root from the old version. Change its ownership once, in a controlled step, to 10001. On Kubernetes, `fsGroup` can handle this.
- **To a folder in the image.** Create it with the right owner at build time, for example `COPY --chown=10001:10001` or a `RUN install -d -o 10001 -g 10001 /data`. Uploads still belong in a volume or object storage, not in the container's layer.
- **To temporary files.** Mount a `tmpfs` at that path.

**Common mistake:** `chmod -R 777`, or starting as root and forgetting to drop privileges. If a start-up step truly needs root, do it in a separate one-time job, and keep the long-running process non-root.

</details>

## Practice and references

**Exercise:** The same API now needs a private Python package at build time, from an index that requires a token. Someone proposes `ARG PIP_TOKEN`. Why is that unsafe, and what do you write instead?

<details>
<summary>Answer key</summary>

Docker's documentation says build arguments are inappropriate for secrets, because they persist in the final image. They can also appear in provenance attestations in `max` mode. Use a secret mount:

```dockerfile
RUN --mount=type=secret,id=pip_conf,target=/etc/pip.conf \
    --mount=type=cache,target=/root/.cache/pip \
    /venv/bin/pip install -r requirements.txt
```

```bash
docker build --secret id=pip_conf,src="$HOME/.config/pip/pip.conf" -t orders:good .
```

The file exists only while that instruction runs. To verify, search `docker history --no-trunc` and the image's files for the token; you should find nothing.

</details>

**References**

- Official: [Building best practices](https://docs.docker.com/build/building/best-practices/) — Reading goal: read the parts on `USER`, pinning base images and `.dockerignore`.
- Official: [Build secrets](https://docs.docker.com/build/building/secrets/) — Reading goal: use secret mounts instead of `ARG` or `ENV`.
- Official: [Dockerfile reference: HEALTHCHECK](https://docs.docker.com/reference/dockerfile/#healthcheck) — Reading goal: learn the options, and the meaning of the start period.
- Study: [Docker build checks](https://docs.docker.com/reference/build-checks/) — Reading goal: review the list of rules, and decide which ones should fail your CI.

**Related:** [F-053 Dockerfile instructions](../01-foundations/F-053-dockerfile-cmd-entrypoint-run-copy-add.md) · [P-052 smaller images and faster builds](P-052-docker-multi-stage-build-cache.md) · [S-052 hardening a container host](../03-senior/S-052-docker-container-hardening-socket-and-root.md)
