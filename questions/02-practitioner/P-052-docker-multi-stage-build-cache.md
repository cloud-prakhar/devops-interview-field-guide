# P-052 · A one-line change takes minutes to build and ships 431 MB

> “Our Go service is a single binary, but its image is over 400 MB. Changing one line of code rebuilds everything, and in CI it's even worse, because nothing seems to be cached. Fix both the size and the build time. Show me what you'd change and how you'd measure it.”

**ID:** P-052 · **Band:** Practitioner · **Technology:** Docker · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Performance, Cost · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **Size and speed are two problems.** Multi-stage builds fix size. Layer order and cache mounts fix speed.
- **You can explain when a cached layer is reused,** and that one miss rebuilds everything after it.
- **You know why CI is slow:** a fresh runner has an empty cache, so the cache has to come from somewhere.
- **You choose the final base deliberately,** and know what you lose with `scratch` or distroless.
- **You measure before and after,** changing one thing at a time.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd treat them separately and measure first: `docker image ls` and `docker history` for size, and a timed rebuild after a one-line change for speed.

For size, the image contains the Go compiler, the module cache and the source, and none of that is needed to run. I'd use a multi-stage build: compile in the Go image, then copy only the binary into a minimal final image. For a static Go binary that can be `scratch`, plus the CA certificates if it calls HTTPS services.

For speed, I'd look at the order. If `COPY . .` comes before the module download, any code change invalidates the download too. So I copy `go.mod` and `go.sum` first, download, then copy the code.

That still recompiles every package, because the compile step runs from scratch when code changes. A cache mount fixes that: the Go build cache persists between builds on the same builder, without ending up in the image.

In CI, each runner starts empty. I'd export the layer cache to our registry with `mode=max`, so intermediate stages are included. One warning: that exports *layers*, not the contents of cache mounts. For those I need a builder that persists between jobs.

Then I'd time the same one-line change again and compare.”

</details>

## How it works and why

**How the layer cache decides.** For each instruction, the builder asks whether it already has a result for this exact step with the same inputs.

- For `COPY` and `ADD`, it compares file contents and metadata by checksum. A changed modification time alone doesn't matter.
- For `RUN`, it compares the command text and what came before. It doesn't notice that a package was updated on the internet. That's why the security fixes you expect may not arrive until you use `--no-cache` or a new base.
- After the first miss, every later step runs again.

**Three tools, three jobs.**

| Technique | Fixes | Limit |
| --- | --- | --- |
| Multi-stage build | Size and attack surface | Doesn't speed up compiling |
| Dependencies before code | Repeated downloads | Compiling still starts fresh |
| `RUN --mount=type=cache` | Repeated compiling and downloads | Lives on one builder |
| Registry or GitHub Actions cache | Empty CI runners | Time to transfer; layers only |

**Why deleting files later doesn't help.** Layers only add. `RUN rm` in a later step hides the file while the earlier layer keeps it. The multi-stage build works because the final image never had those layers.

The diagram shows the two caches: blue layers are reused if nothing before them changed, and amber mounts persist beside the build and never ship.

```mermaid
flowchart LR
  M["COPY go.mod go.sum"] -->|"unchanged"| DL["go mod download<br/>layer reused"]
  DL -->|"next step"| S["COPY . .<br/>code changed: cache miss"]
  S -->|"must run again"| G["go build"]
  CM[("cache mounts<br/>modules + compiled packages")] <-->|"read and write"| G
  G -->|"COPY --from=build /server"| FI["FROM scratch<br/>binary + CA certificates<br/>9.45 MB"]
  classDef hit fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef miss fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef cache fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ship fill:#dcfce7,stroke:#15803d,color:#14532d
  class M,DL hit
  class S,G miss
  class CM cache
  class FI ship
```

## Worked example

Real builds with Go 1.27.5 on Docker Engine 29.1.3, 16 cores. The service is a small HTTP server that uses the Prometheus client library.

**The starting point:**

```dockerfile
FROM golang:1-alpine
WORKDIR /src
COPY . .
RUN go build -o /server .
CMD ["/server"]
```

**The result:**

```dockerfile
# syntax=docker/dockerfile:1
FROM golang:1-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY . .
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /server .

FROM scratch
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=build /server /server
USER 10001:10001
ENTRYPOINT ["/server"]
```

**Measured, one run each, so read them as rough sizes of effect:**

| Version | Image size | First build | After a one-line change |
| --- | ---: | ---: | ---: |
| Single stage | 431 MB | 16.7 s | 20.9 s |
| Multi-stage, dependencies first | 9.45 MB | 16.5 s | 10.8 s |
| … plus cache mounts | 9.45 MB | 20.7 s | **2.2 s** |

Multi-stage gave the size. Cache mounts gave most of the speed. The first build is no faster, because there's nothing to reuse yet.

**Proof that deleting later doesn't shrink an image.** Both create a 50 MB file and remove it:

```text
$ docker image ls --format '{{.Tag}} {{.Size}}' f052 | grep rm
rm-same 8.3MB          # RUN dd … && rm /big
rm-separate 60.7MB     # RUN dd …   then   RUN rm /big
```

**For CI, share the layers through a registry:**

```bash
docker buildx build \
  --cache-from type=registry,ref=registry.example.com/shop/orders:buildcache \
  --cache-to   type=registry,ref=registry.example.com/shop/orders:buildcache,mode=max \
  -t registry.example.com/shop/orders:abc123 --push .
```

`mode=min`, the default, exports only the layers in the final image. For a multi-stage build that misses the expensive stages, so use `mode=max`. The default `docker` builder supports this only with the containerd image store turned on. Otherwise create a builder with `docker buildx create --use`.

**What `scratch` costs you.** There's no shell to look around with:

```text
$ docker exec g52 sh
OCI runtime exec failed: ... exec: "sh": executable file not found in $PATH
```

Plan for that: good logs and metrics, plus a debug container that joins the same namespaces, for example `docker run -it --network container:g52 --pid container:g52 alpine:3.22`.

## What changes if…

**Follow-up:** “We applied this to a Python service with `alpine` as the base, because it's the smallest. Now the build takes 12 minutes instead of one. Why?”

<details>
<summary>Worked answer</summary>

Alpine uses the musl C library, while most Linux distributions use glibc. Python packages with compiled code are published as ready-made wheels. If a package has no musl wheel for your version and architecture, `pip` falls back to compiling it from source, which needs a compiler and a lot of time.

- **Confirm** in the build log: `Building wheel for …` or a `.tar.gz` download instead of a `.whl`.
- **Usual fix:** use a Debian-based `slim` image, which can use the common glibc wheels. The base is bigger, but the build is quicker, and nobody maintains a compiler toolchain.
- **If you must stay on Alpine:** build the wheels once in a build stage, and cache them.

**Common mistake:** choosing a base by its size alone. The size of your dependencies, patching, debugging and build time usually matter more than 70 MB of base layers that every service shares anyway.

</details>

## Practice and references

**Exercise:** For this Node.js Dockerfile, name every step that runs again when only `src/index.js` changes. Then reorder it so that dependencies are installed only when they change.

```dockerfile
FROM node:22-slim
WORKDIR /app
COPY . .
RUN npm ci
RUN npm run build
CMD ["node", "dist/index.js"]
```

<details>
<summary>Answer key</summary>

`COPY . .` changes, so `npm ci` and `npm run build` both run again. Reordered, with development dependencies left behind:

```dockerfile
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
RUN npm run build && npm prune --omit=dev

FROM node:22-slim
WORKDIR /app
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/dist ./dist
USER node
CMD ["node", "dist/index.js"]
```

Now a code change runs only `COPY . .` and the build. Add `node_modules` and `dist` to `.dockerignore`, or your local copies will change the checksum and end up in the image. I haven't run this one, so check it against your own project.

</details>

**References**

- Official: [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/) — Reading goal: learn named stages, `--from` and `--target`.
- Official: [Build cache invalidation](https://docs.docker.com/build/cache/invalidation/) — Reading goal: know exactly what makes each instruction miss the cache.
- Official: [Cache storage backends](https://docs.docker.com/build/cache/backends/) — Reading goal: compare the registry, GitHub Actions and inline caches, and `min` with `max`.
- Study: [Optimize cache usage in builds](https://docs.docker.com/build/cache/optimize/) — Reading goal: apply its checklist to one of your own Dockerfiles.

**Related:** [P-051 production-ready Dockerfile](P-051-docker-production-ready-dockerfile-review.md) · [P-015 a slow CI pipeline](P-015-speed-up-a-slow-ci-pipeline.md) · [L-054 the cost of builds and registries](../04-lead/L-054-docker-build-registry-storage-cost.md)
