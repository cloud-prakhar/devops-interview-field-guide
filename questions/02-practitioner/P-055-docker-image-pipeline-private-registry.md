# P-055 · Design the image pipeline from commit to private registry

> “Today a developer builds the image on a laptop, pushes it as `latest`, and the servers pull it. Yesterday two servers ran different code, both called `latest`. Design the pipeline from commit to production, with a private registry. How is the image named, who may push it, how do the servers log in, and how do you know production runs exactly what was tested?”

**ID:** P-055 · **Band:** Practitioner · **Technology:** Docker · **Style:** Architecture · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Security, Reliability · **Also:** GitHub Actions · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **Build once, promote the same image.** No rebuild for staging or production.
- **A tag can move; a digest can't.** Deploy by digest, and use tags for people.
- **Separate identities:** the pipeline can push, servers can only pull, and laptops can't push releases.
- **Short-lived credentials** instead of a shared registry password.
- **Failure paths:** the registry is down, a scan finds something, or a release must be rolled back.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The root cause is that `latest` is a movable label. The two servers pulled at different times and got different images with the same name. So the main principle is: build once, identify the image by its digest, and move that same digest through the environments.

On a pull request, continuous integration (CI) builds the image, runs the tests against it and scans it, but doesn't push a release. On merge to `main`, it builds, tests, then pushes to the private registry with the commit hash as the tag. The registry returns a digest, a hash of the image's manifest. The pipeline passes that digest to the deploy step. Staging gets it first. Production gets the same one after approval. Nothing is rebuilt.

For access, only the pipeline can push release repositories, using its short-lived job token or a cloud role through OpenID Connect, not a stored password. Servers get a read-only identity. Developers can pull, but not push. And I'd turn on tag immutability if the registry supports it.

For failures: servers keep the current and previous image locally, so a restart doesn't depend on the registry, and rollback means deploying the previous digest. If the registry is down, we can't release or add servers, but what's running keeps running.

And to answer ‘what's in production?’, I'd ask the servers for the running digest and compare it with the deploy record. The commit is in the image's labels.”

</details>

## How it works and why

**How an image is named.** `registry.example.com/shop/orders:3f9c2ab` has a registry, a repository and a tag. A tag points to a manifest. The manifest lists the configuration and the layers, each by hash. The **digest** is the hash of that manifest, so if any byte changes, the digest changes.

| Reference | Can it change? | Use it for |
| --- | --- | --- |
| `:latest`, `:main` | Yes, on any push | Local experiments, never deployments |
| `:3f9c2ab` (commit) | Only if someone overwrites it | People, search, clean-up rules |
| `@sha256:…` | No | Deployments and signatures |

**The design.** Blue is CI, purple the registry, green the environments. The digest is the only thing handed over after the push.

```mermaid
flowchart LR
  PR["Pull request"] -->|"build, test, scan;<br/>no push"| CI1["CI check"]
  M["Merge to main"] -->|"build once"| B["Build image"]
  B -->|"run tests in the image"| T["Test + scan gate"]
  T -->|"push as :commit<br/>job token, write"| REG[("Private registry")]
  REG -->|"returns digest"| ST["Staging<br/>orders@sha256:…"]
  ST -->|"smoke test + approval,<br/>same digest"| PD["Production<br/>orders@sha256:…"]
  REG -->|"pull, read-only identity"| ST
  REG -->|"pull, read-only identity"| PD
  PD -.->|"rollback: previous digest"| PD
  T -.->|"fixable critical found"| X["Stop, tell the author"]
  classDef ci fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef reg fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef env fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class PR,M,CI1,B,T ci
  class REG reg
  class ST,PD env
  class X bad
```

**Who can do what.**

| Identity | Push | Pull | Credential |
| --- | --- | --- | --- |
| CI on `main` | Its own repository | Yes | Job token, or a cloud role through OpenID Connect (OIDC) |
| CI on pull requests | No | Base images | Read-only token |
| Servers | No | Release repositories | Instance or workload identity |
| Developers | A development repository | Yes | Personal login |

**About `docker login`.** Without a credential helper, Docker stores the login in `~/.docker/config.json` as base64, which is encoding, not encryption. Use a credential helper on servers, and pass the password with `--password-stdin`, so it doesn't end up in the shell history.

**Public base images are a dependency too.** Docker Hub limits pulls: on the date above, 100 per 6 hours per IPv4 address (or IPv6 /64) for anonymous users, and 200 for a signed-in personal account. Runners that share an address can hit this quickly. Sign in, or copy base images to your own registry.

## Worked example

**A minimal workflow for GitHub Container Registry.** I checked it with `actionlint`; replace the placeholders before you use it.

```yaml
name: image
on:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    outputs:
      digest: ${{ steps.push.outputs.digest }}
    steps:
      - uses: actions/checkout@v7
      - uses: docker/setup-buildx-action@v4
      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - name: Build for testing
        uses: docker/build-push-action@v7
        with:
          load: true
          tags: orders:test
          cache-from: type=gha
          cache-to: type=gha,mode=max
      - name: Test the image itself
        run: docker run --rm orders:test python -m unittest
      - name: Push the release
        id: push
        uses: docker/build-push-action@v7
        with:
          push: true
          sbom: true
          tags: ghcr.io/<your-org>/orders:${{ github.sha }}
          labels: org.opencontainers.image.revision=${{ github.sha }}
          cache-from: type=gha
  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment: production
    steps:
      - run: ./deploy.sh "ghcr.io/<your-org>/orders@${DIGEST}"
        env:
          DIGEST: ${{ needs.build.outputs.digest }}
```

To stay short, it leaves out the scan gate and the staging step from the diagram. The second build step reuses the cached layers. A stricter design pushes a candidate first, tests it *by digest*, and only then adds the release tag, so the tested and released images are identical by definition. For real use, pin actions to a full commit hash, as in [S-015](../03-senior/S-015-actions-supply-chain-pinning-and-attestations.md).

**Reproduce yesterday's incident.** Real run with a local `registry:3` that requires a login:

```text
$ docker push 127.0.0.1:15000/shop/orders:aaa111
no basic auth credentials
$ echo "$PASSWORD" | docker login 127.0.0.1:15000 -u ci --password-stdin
WARNING! Your credentials are stored unencrypted in '…/config.json'.
Login Succeeded
$ docker push 127.0.0.1:15000/shop/orders:main
main: digest: sha256:03fb432a3163… size: 735
```

Then I pushed a second build to the same `main` tag, removed the local copies and ran both references:

```text
$ docker run --rm 127.0.0.1:15000/shop/orders:main cat /version
bbb222                                       # the tag moved
$ docker run --rm 127.0.0.1:15000/shop/orders@sha256:03fb432a3163… cat /version
aaa111                                       # the digest didn't
```

**What's running on a server?**

```bash
docker inspect -f '{{.Config.Image}}' orders                      # the reference used to start it
docker image inspect -f '{{index .RepoDigests 0}} {{index .Config.Labels "org.opencontainers.image.revision"}}' \
  "$(docker inspect -f '{{.Image}}' orders)"                      # digest and commit
```

## What changes if…

**Follow-up:** “At 2 a.m. a server fails, its replacement starts, and the pull fails. The old servers are fine. What could it be, and how do you design for it?”

<details>
<summary>Worked answer</summary>

The running servers already have the image. Only the new one needs the registry. Read the exact error:

| Error | Likely cause |
| --- | --- |
| `no basic auth credentials`, `unauthorized` | Missing or expired login on the new machine |
| `manifest unknown` | A clean-up rule deleted the image, or a typo |
| `toomanyrequests` or status 429 | A pull rate limit on a public registry |
| Timeout, TLS error | Network, proxy, or the registry is down |

Design changes:
- **Never expire a deployed digest.** Clean-up rules must know what's running and what you could roll back to.
- **Machine identity instead of a stored password,** so a new server can log in without a manual step.
- **Test the replacement path** regularly by replacing a healthy server during the day.
- **For critical services,** replicate the registry to a second region, or put the current image in the machine image.

**Common mistake:** falling back to `latest` when the pull by digest fails. The server starts, but with unknown code, which is the original incident again.

</details>

## Practice and references

**Exercise:** Your clean-up rule says “keep the newest 20 images per repository”. A busy service releases 15 times a day. Give two ways this rule can cause an incident, and write a safer rule in words.

<details>
<summary>Answer key</summary>

- After less than two days, the image from Friday is gone. If production is still on it because of a release freeze, a new server can't pull it.
- Rollback to last week's version is impossible.

Safer: keep every digest that's deployed in any environment, plus the previous ones you'd roll back to (say, 30 days of production releases). Expire untagged images and pull-request images after 14 days. Preview the rule before you turn it on, and alert on `manifest unknown` errors.

</details>

**References**

- Official: [Docker build with GitHub Actions](https://docs.docker.com/build/ci/github-actions/) — Reading goal: see the official actions and what each one does.
- Official: [Building best practices: pin base image versions](https://docs.docker.com/build/building/best-practices/#pin-base-image-versions) — Reading goal: understand tags and digests, and the cost of pinning.
- Official: [Docker Hub pull usage and limits](https://docs.docker.com/docker-hub/usage/pulls/) — Reading goal: check the current limits, and how pulls are counted.
- Official: [Working with the Container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) — Reading goal: learn why `GITHUB_TOKEN` is preferred over a personal token.
- Study: [Cache management with GitHub Actions](https://docs.docker.com/build/ci/github-actions/cache/) — Reading goal: choose a cache type for your own workflow.

**Related:** [P-013 keyless cloud access from GitHub Actions](P-013-github-actions-oidc-to-aws.md) · [P-034 ImagePullBackOff](P-034-kubernetes-rollout-stuck-imagepullbackoff.md) · [L-055 a delivery platform for the whole company](../04-lead/L-055-docker-container-delivery-platform.md)
