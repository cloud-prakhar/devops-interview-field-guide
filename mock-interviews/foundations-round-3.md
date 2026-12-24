# Foundations mock interview · Round 3

A 45-minute round for candidates with 0–2 years of experience. It's all Docker: what a container is, how an image is started, how to reach it, and where its data lives.

[← Mock interviews](README.md) · [Home](../README.md) · [Foundations questions](../questions/01-foundations/README.md)

## Plan

| Time | Question | Style |
| --- | --- | --- |
| 0–10 min | [F-051 · What happens when you type `docker run`?](../questions/01-foundations/F-051-docker-architecture-and-container-lifecycle.md) | Concept |
| 10–21 min | [F-053 · Write a Dockerfile: RUN, COPY, ADD, CMD and ENTRYPOINT](../questions/01-foundations/F-053-dockerfile-cmd-entrypoint-run-copy-add.md) | Hands-on |
| 21–31 min | [F-054 · The container is running, but the browser can't reach it](../questions/01-foundations/F-054-docker-port-published-but-unreachable.md) | Incident |
| 31–42 min | [F-055 · We recreated the database container and the data is gone](../questions/01-foundations/F-055-docker-volumes-bind-mounts-lost-database.md) | Incident |
| 42–45 min | Candidate's questions, then the interviewer notes scores | — |

## Follow-ups

**After F-051:** “You change a value in the file you pass with `--env-file`, then run `docker restart web`. The app still uses the old value. Why?”

<details>
<summary>Answer</summary>

Environment variables are fixed when the container is *created*. `docker restart` stops and starts the same container, with the same settings.
- **Fix:** remove the container and run it again with the new file. Check first that its data is in a volume, because the writable layer is lost.
- **Confirm:** `docker inspect -f '{{json .Config.Env}}' web`.
- The same applies to a new image: pulling it doesn't change containers that already exist.

</details>

**After F-053:** “Someone runs `docker run -it mytool bash` to look around inside, and your script complains about an unknown argument `bash`. What happened, and what should they type?”

<details>
<summary>Answer</summary>

The image has an `ENTRYPOINT`, so `bash` replaced only `CMD` and was passed to the script as an argument.
- **New container with a shell:** `docker run --rm -it --entrypoint bash mytool`. The option goes before the image name.
- **Container that's already running:** `docker exec -it <name> bash`.
- If the image has no `bash`, try `sh`.

</details>

**After F-054:** “The container has been running for a week without `-p`, and now you need to reach it from the host. Can you add the port?”

<details>
<summary>Answer</summary>

Not to the existing container: published ports are part of the settings chosen when it's created.
- **Recreate it** with `-p 127.0.0.1:8080:8000`, after checking that its data is in a volume.
- **For a quick test without recreating it,** run a temporary container on the same network and call the first one by name and container port. This needs a user-defined network.
- `EXPOSE` in the Dockerfile wouldn't have helped. It's only documentation.

</details>

**After F-055:** “You mount an empty host folder over `/etc/nginx`, to edit the configuration later, and nginx no longer starts. With a new named volume it did start. Why the difference?”

<details>
<summary>Answer</summary>

- **Bind mount:** the empty host folder hides everything the image had in `/etc/nginx`, so nginx finds no configuration.
- **New, empty named volume:** Docker first copies the image's files into it, so the configuration is there.
- **Better:** mount only the file you want to change, read-only: `-v "$PWD/default.conf:/etc/nginx/conf.d/default.conf:ro"`.

</details>

## Evaluation criteria

Score each question 1–3 with one sentence of evidence.

| Score | What it looks like |
| --- | --- |
| 3 — Strong | Explains the mechanism in plain words (process, layers, entrypoint, network, volume), checks state before changing it, and says how to confirm the fix |
| 2 — Acceptable | Knows the right command, but not why it works, or mixes up restarting and recreating |
| 1 — Concern | Deletes containers or volumes to “start fresh” without checking for data, or publishes ports to everyone without noticing |

Also note:
- **Vocabulary:** does the candidate separate image from container, and host port from container port?
- **Safety:** do they ask where the data is before removing anything?
- **Evidence:** do they use `docker ps -a`, `logs` and `inspect` before guessing?

A strong Foundations candidate can predict what survives a restart, a recreate and a prune, and explains why.
