# F-053 · Write a Dockerfile: RUN, COPY, ADD, CMD and ENTRYPOINT

> “Here's a one-file Python script. Write me a Dockerfile so that `docker run mytool` shows the help text, and `docker run mytool --port 9000` passes that option to the script. Talk me through each instruction as you write it. Why that one and not the alternatives?”

**ID:** F-053 · **Band:** Foundations · **Technology:** Docker · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Reliability · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **Build time versus run time.** `RUN` executes while building and its result is saved in the image. `CMD` and `ENTRYPOINT` only record what to run later.
- **`ENTRYPOINT` is the program; `CMD` is its default arguments.** Arguments after the image name replace `CMD`, not `ENTRYPOINT`.
- **You use the exec (JSON array) form** and can say why: the program becomes process ID (PID) 1 and receives signals.
- **`COPY` by default.** `ADD` only when you need what it adds: unpacking a local archive or downloading.
- **You know that deleting a file in a later step doesn't remove it from the image.**

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I start with `FROM python:3.13-slim`, a small base that already has Python. `WORKDIR /app` sets the folder. If I had dependencies, I'd use `RUN pip install` here: `RUN` executes during the build, and the installed files become part of the image.

Then `COPY app.py .` to bring my script in. I use `COPY` rather than `ADD`, because `ADD` has extra behaviour: it unpacks local tar archives and can download from a URL. If I don't need that, `COPY` is clearer.

For running, I use `ENTRYPOINT ["python", "app.py"]` and `CMD ["--help"]`. The entrypoint is the fixed program, and the command holds default arguments. So `docker run mytool` runs `python app.py --help`. With `docker run mytool --port 9000`, my arguments replace `CMD`, and it runs `python app.py --port 9000`. If I'd used only `CMD`, then `--port` would have replaced the whole command, and Docker would try to run a program called `--port`.

I write both as JSON arrays, the exec form. In shell form, Docker runs `/bin/sh -c "…"`, so the shell becomes PID 1. It usually doesn't pass SIGTERM on to my program, so `docker stop` waits 10 seconds and then kills it.”

</details>

## How it works and why

**The five instructions.**

| Instruction | When it acts | Purpose |
| --- | --- | --- |
| `RUN` | Build | Execute a command, save the file changes as a layer |
| `COPY` | Build | Copy files from the build context or another build stage |
| `ADD` | Build | Like `COPY`, plus unpack local tar archives and fetch URLs or Git repositories |
| `ENTRYPOINT` | Container start | The program to run |
| `CMD` | Container start | Default arguments, or the default program if there's no entrypoint |

Only the last `CMD` in a Dockerfile takes effect. The same goes for `ENTRYPOINT`.

**How `CMD` and `ENTRYPOINT` combine** (exec form):

| Dockerfile has | `docker run image` | `docker run image X` |
| --- | --- | --- |
| `CMD ["app", "a"]` | `app a` | `X` |
| `ENTRYPOINT ["app"]` | `app` | `app X` |
| `ENTRYPOINT ["app"]` + `CMD ["a"]` | `app a` | `app X` |
| `ENTRYPOINT app` (shell form) | `sh -c "app"` | `sh -c "app"`; X is ignored |

To replace the entrypoint for one run, use `docker run --entrypoint`. It's handy for debugging.

**Exec form and shell form.** Exec form, `["python", "app.py"]`, starts the program directly. Shell form, `python app.py`, runs it through `/bin/sh -c`. A shell is useful for variables or `&&` in a `RUN` step. For the main process it's a problem, because signals reach the shell rather than your application.

**Layers never forget.** Each `RUN`, `COPY` and `ADD` creates a layer on top of the previous ones. Deleting a file in a later layer only hides it. Anyone with the image can still read the earlier layer.

The diagram follows one Dockerfile through both phases: blue happens in the build, green each time a container starts.

```mermaid
flowchart LR
  F["FROM<br/>base layers"] -->|"add"| R["RUN<br/>install packages"]
  R -->|"add"| C["COPY<br/>your code"]
  C -->|"record settings"| M["ENTRYPOINT + CMD<br/>saved as metadata"]
  M -->|"docker run image"| D["entrypoint + CMD<br/>app.py --help"]
  M -->|"docker run image --port 9000"| O["entrypoint + your arguments<br/>app.py --port 9000"]
  classDef build fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef meta fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef run fill:#dcfce7,stroke:#15803d,color:#14532d
  class F,R,C build
  class M meta
  class D,O run
```

## Worked example

Real runs on Docker Engine 29.1.3. The script prints its arguments and, with `--serve`, waits for SIGTERM.

```dockerfile
FROM python:3.13-slim
COPY app.py /app.py
COPY b.tgz /copy/
ADD b.tgz /add/
ENTRYPOINT ["python", "/app.py"]
CMD ["--help-me"]
```

**`CMD` gives defaults, and arguments replace it:**

```text
$ docker run --rm f053:exec
args: ['--help-me']
$ docker run --rm f053:exec --port 9000
args: ['--port', '9000']
```

**`ADD` unpacked the archive, `COPY` didn't:**

```text
$ docker run --rm --entrypoint ls f053:exec -R /copy /add
/add:
a.txt

/copy:
b.tgz
```

**Exec form against shell form.** The second image uses `ENTRYPOINT python /app.py --serve; echo done`.

| | PID 1 in the container | `docker stop` took | Exit code |
| --- | --- | --- | --- |
| Exec form | `python /app.py --serve` | 0.26 s, and the app logged `SIGTERM received, closing` | 0 |
| Shell form | `/bin/sh -c python /app.py --serve; echo done` | 10.3 s | 137 (killed) |

**Let Docker check your file.** `docker build --check` reviews a Dockerfile without building it:

```text
WARNING: JSONArgsRecommended - https://docs.docker.com/go/dockerfile/rule/json-args-recommended/
JSON arguments recommended for ENTRYPOINT to prevent unintended behavior related to OS signals
```

## What changes if…

**Follow-up:** “A teammate did `COPY secret.txt /` and then `RUN rm /secret.txt`. They say it's safe because the file isn't in the container. Are they right?”

<details>
<summary>Worked answer</summary>

No. The file is hidden, not removed. I built exactly that and looked inside:

```text
$ docker run --rm f053:sec ls /secret.txt
ls: /secret.txt: No such file or directory
$ docker save f053:sec -o s.tar      # then unpack the layers
secret.txt            <- still in the COPY layer, readable
.wh.secret.txt        <- marker in the next layer that hides it
```

If that image was pushed, treat the secret as leaked and **rotate it**. To fix the build:
- Keep secrets out of the build context with a `.dockerignore` file.
- If a build step truly needs a secret, use a build secret: `RUN --mount=type=secret,id=token …`. It's available only during that step and isn't saved in a layer.
- Give run-time secrets to the container when it starts, not to the image.

**Common mistake:** using `ARG` or `ENV` for the secret instead. Docker's documentation says both are inappropriate for secrets, because the values can persist in the final image.

</details>

## Practice and references

**Exercise:** An image has `ENTRYPOINT ["ping"]` and `CMD ["-c", "1", "localhost"]`. What runs in each case?

1. `docker run img`
2. `docker run img -c 3 example.com`
3. `docker run --entrypoint sh img`

Then rewrite `RUN apt-get update` followed by a separate `RUN apt-get install -y curl` properly.

<details>
<summary>Answer key</summary>

1. `ping -c 1 localhost`
2. `ping -c 3 example.com`: the arguments replace all of `CMD`.
3. `sh`, with no arguments. Overriding the entrypoint also clears the image's default `CMD`.

Combine the two steps, so a cached, outdated package list is never paired with a newer install line:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
```

The clean-up has to be in the same `RUN`. In a later one it wouldn't make the image smaller.

</details>

**References**

- Official: [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) — Reading goal: study the table of `CMD` and `ENTRYPOINT` combinations, and shell versus exec form.
- Official: [Building best practices](https://docs.docker.com/build/building/best-practices/) — Reading goal: read the advice on `ADD` or `COPY`, and on `apt-get`.
- Official: [Build secrets](https://docs.docker.com/build/building/secrets/) — Reading goal: learn the two steps for passing a secret to a build.
- Study: [Build checks: JSONArgsRecommended](https://docs.docker.com/reference/build-checks/json-args-recommended/) — Reading goal: see the signal problem explained, with workarounds.

**Related:** [F-019 SIGTERM versus SIGKILL](F-019-sigterm-versus-sigkill.md) · [P-051 make a Dockerfile production-ready](../02-practitioner/P-051-docker-production-ready-dockerfile-review.md) · [P-052 smaller images and faster builds](../02-practitioner/P-052-docker-multi-stage-build-cache.md)
