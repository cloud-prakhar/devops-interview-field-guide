# L-033 · Python or Go for the platform team's tools?

> “Your platform team writes everything in Python today. A new hire argues that the next tools, including a CLI every engineer installs and a Kubernetes controller, should be in Go. Others want to stay all-Python. You decide. How?”

**ID:** L-033 · **Band:** Lead · **Technology:** Python · **Style:** Decision · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Performance · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Decide per type of tool, not per language preference.** Distribution, runtime constraints, the ecosystem the tool must live in, and who maintains it.
- **Concrete trade-offs:**
  - Go builds a single static binary, starts quickly and cross-compiles easily;
  - Python is faster to write and change, and strong for glue code, data work and AWS automation;
  - Python CLIs need an interpreter and dependency management on every machine.
- **Ecosystem fit.** Kubernetes controllers are usually built in Go on client-go, the same libraries Kubernetes itself uses. Both languages have officially supported Kubernetes clients, though.
- **Team cost:** hiring, reviews, on-call debugging, shared libraries and CI templates for a second language. Two languages are a real cost, so the choice is deliberate and limited.
- **A written decision** with criteria, a default and a review date, and no rewrites of working Python tools without a reason.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd frame it as which tools benefit from which language, then pick a default and a limited exception, and write it down.

Criteria I'd use:
- **Distribution:** who installs it, and on what?
- **Runtime limits:** start-up time, memory, image size.
- **Ecosystem:** which libraries does the tool depend on?
- **Change rate:** how often does the logic change?
- **People:** who will maintain it and be on call for it?

Applied to our cases. The CLI every engineer installs is a strong case for Go. One static binary per OS and architecture, no interpreter or virtualenv to break on laptops, and it starts in milliseconds. In a quick test, the same small health-check tool was a 5.9 MB binary starting in about 1.4 ms, against 38 ms for the Python version, and 138 ms just to import boto3. The container image was 5.94 MB against 120 MB.

The Kubernetes controller also leans Go. client-go and the controller tooling are what Kubernetes itself is built with, and most examples and operational knowledge assume them. Python has an officially supported Kubernetes client too, so a simple script that lists or patches resources is fine in Python.

Glue and automation, like cost reports, AWS cleanup jobs and data checks, stay Python. That's where we're fastest, boto3 is first class, and start-up time doesn't matter for a cron job.

So the decision: Python stays the default. Go is approved for distributed CLIs and controllers. We invest once in a Go template with CI, linting and release builds, mirroring our Python standard, and we don't rewrite working Python tools unless they hit a limit Go solves. I'd review it in six months: how many Go tools exist, review turnaround, and incidents per tool.”

</details>

## How it works and why

**What each language brings to platform work.**

| Concern | Go | Python |
| --- | --- | --- |
| Distribution | One static binary per OS and architecture; cross-compile with `GOOS`/`GOARCH` | Needs an interpreter and dependencies; packaging and virtualenvs per machine |
| Start-up and footprint | Milliseconds; tiny `FROM scratch` images | Tens of milliseconds, more with heavy imports; larger base images |
| Kubernetes controllers | client-go, the libraries Kubernetes itself uses | Official Python client; fewer controller frameworks and examples |
| AWS automation and data | Good SDK, more verbose | boto3; very fast to write; strong data libraries |
| Change speed for small scripts | Slower to write; compiler catches more | Fastest to write; needs types and tests for safety |
| Dependencies | `go.mod` plus `go.sum` checksums; minimal version selection | Lock files and hash checking need deliberate setup |
| Compatibility | Go 1 promise: programs keep compiling unchanged across Go 1 releases | Version upgrades occasionally remove or change APIs |

**Sources for the claims.**
- Kubernetes lists officially supported client libraries maintained by SIG API Machinery, including Go (`kubernetes/client-go`) and Python (`kubernetes-client/python`).
- Go's compatibility document says programs written to the Go 1 specification are intended to continue to compile and run correctly, unchanged, over its lifetime.
- Go's dependency docs say `go.sum` holds checksums of the modules you depend on, used to verify the integrity of downloaded modules.
- Python, by contrast, does remove things: under PEP 594, old standard-library modules such as `telnetlib`, `cgi` and `nntplib` were deprecated in Python 3.11 and removed in 3.13, so tools that import them break on upgrade.

**The hidden cost of a second language.** Every language needs a template, CI, linting, security scanning, a release process, shared libraries, reviewers and on-call knowledge. Two languages double that platform work. The decision should limit where the second one is used, and fund the setup.

The diagram is the decision rule the team writes down: questions in order, ending at a default or an approved exception.

```mermaid
flowchart LR
  Q1{"installed by many people<br/>on laptops or nodes?"} -->|"yes"| GO["Go: static binary,<br/>release builds per OS/arch"]
  Q1 -->|"no"| Q2{"Kubernetes controller<br/>or operator?"}
  Q2 -->|"yes"| GO2["Go: client-go<br/>and controller tooling"]
  Q2 -->|"no"| Q3{"tight start-up or<br/>memory limits?"}
  Q3 -->|"yes, measured"| GO3["Go"]
  Q3 -->|"no"| PY["Python (default):<br/>automation, AWS, data"]
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef go fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef py fill:#dcfce7,stroke:#15803d,color:#14532d
  class Q1,Q2,Q3 q
  class GO,GO2,GO3 go
  class PY py
```

## Worked example

**The same small health-check CLI in both languages:** check each URL with a timeout, print the status, exit 1 if any is down or returns 5xx. The Go version is 39 lines, the Python version 28. Both behaved identically against a local server (real run):

```text
$ ./healthcheck http://127.0.0.1:8961/ http://127.0.0.1:8962/
200 http://127.0.0.1:8961/
DOWN http://127.0.0.1:8962/: Get "http://127.0.0.1:8962/": dial tcp 127.0.0.1:8962: connect: connection refused
go exit=1
$ python3 healthcheck.py http://127.0.0.1:8961/ http://127.0.0.1:8962/
200 http://127.0.0.1:8961/
DOWN http://127.0.0.1:8962/: <urlopen error [Errno 111] Connection refused>
py exit=1
```

**The Go build** (multi-stage, Go 1.27.5, `CGO_ENABLED=0`, one `go build` per target):

```dockerfile
FROM golang:1-alpine AS build
WORKDIR /src
COPY go.mod main.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/healthcheck . && \
    CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o /out/healthcheck-arm64 .
FROM scratch
COPY --from=build /out/healthcheck /healthcheck
ENTRYPOINT ["/healthcheck"]
```

**Measurements** (real runs on one Linux x86-64 machine; start-up is the median of 50 runs of `--version`, 20 for the import):

| Measure | Go | Python 3.12 |
| --- | --- | --- |
| Artefact | 5.9 MB static binary (5.5 MB for linux/arm64, from the same build) | 28-line script + interpreter |
| Container image | 5.94 MB (`FROM scratch`) | 120 MB (`python:3.12-slim`) |
| Start-up, `--version` | 1.4 ms | 38.0 ms |
| Start-up, `python3 -c "import boto3"` | — | 138.5 ms |

`file` reported both Go binaries as "statically linked". How much these numbers matter depends on the tool. For a CLI run hundreds of times a day by every engineer, or a sidecar on every node, start-up and footprint count. For a nightly cost report, they don't.

**The written decision** (an illustrative summary):

| Item | Decision |
| --- | --- |
| Default | Python, with the existing tooling standard |
| Approved for Go | Distributed CLIs; Kubernetes controllers and operators; measured start-up or memory limits |
| Not a reason | Preference; "Go is faster" without a measured need |
| Investment | Go template repo: CI, linting, vulnerability scanning, multi-architecture release builds |
| Existing tools | No rewrites unless they hit a limit the change solves |
| Review | In 6 months: number of Go tools, review turnaround, incidents, onboarding feedback |

## What changes if…

**Follow-up:** “Only one engineer on the team knows Go well. Does that change your decision?”

<details>
<summary>Answer</summary>

It changes the rollout and the risk controls, not necessarily the direction:
- **Bus factor first.** One expert is a single point of failure for on-call and reviews. Before the first Go tool reaches production, at least two more engineers pair on it, and the runbooks don't assume Go knowledge for routine operations.
- **Start with the clearest win and the smallest blast radius.** For example, the engineer CLI, which is easy to roll back by pinning the previous release, rather than a controller with cluster-wide permissions.
- **Lean on the template.** Linting, tests and release automation reduce how much each reviewer must know.
- **Set an exit condition.** If in six months the team still can't review and operate Go confidently, keep Go to that one tool and default back to Python.

If the expert is also the main advocate, have someone else write the decision record. That keeps it honest about the costs.

**Common mistake:** letting the language choice follow whoever writes the first prototype. The organisation ends up with tools in four languages, each understood by one person, with no shared CI, security scanning or on-call coverage.

</details>

## Practice and references

**Exercise:** Classify each tool as Python or Go under the decision rule above, and give the deciding criterion: (a) a nightly script that tags untagged EBS volumes; (b) a kubectl plugin all 300 engineers install; (c) a mutating admission webhook in every cluster; (d) a one-off data migration between two databases; (e) a node-level agent on 5,000 hosts with a 50 MB memory budget.

<details>
<summary>Answer key</summary>

- (a) **Python.** AWS automation with boto3, runs once a night, so start-up doesn't matter.
- (b) **Go.** Distributed to many laptops as one static binary per OS and architecture, with nothing to install alongside it.
- (c) **Go**, leaning on client-go and the Kubernetes webhook ecosystem. It's latency-sensitive, because every matching API request waits for it.
- (d) **Python.** Run once, changes quickly, and benefits from data libraries. Its runtime footprint is irrelevant.
- (e) **Go, after measuring.** A fleet-wide agent with a tight memory budget is where a small static binary and predictable footprint pay off. Profile a prototype against the 50 MB budget before deciding.

This is a decision exercise with no cost.

</details>

**References**

- Official: [Kubernetes client libraries](https://kubernetes.io/docs/reference/using-api/client-libraries/) — Reading goal: see which clients SIG API Machinery maintains officially.
- Official: [Go 1 and the future of Go programs](https://go.dev/doc/go1compat) — Reading goal: understand Go's compatibility promise.
- Official: [Go: managing dependencies](https://go.dev/doc/modules/managing-dependencies) — Reading goal: learn what `go.mod` and `go.sum` record.
- Official: [Go command documentation](https://pkg.go.dev/cmd/go) — Reading goal: look up build flags and environment variables such as `CGO_ENABLED`.
- Official: [Python packaging: install packages in a virtual environment](https://packaging.python.org/en/latest/guides/installing-using-pip-and-virtual-environments/) — Reading goal: compare the install story for a Python CLI.
- Official: [PEP 594 – removing dead batteries from the standard library](https://peps.python.org/pep-0594/) — Reading goal: see the modules removed in Python 3.13 and plan for upgrades.
- Study: [Go modules reference: minimal version selection](https://go.dev/ref/mod) — Reading goal: see how Go chooses dependency versions.

**Related:** [L-031 Python tooling standards in CI](L-031-python-tooling-standards-in-ci.md) · [P-033 GIL, threads, asyncio or processes](../02-practitioner/P-033-python-gil-threads-asyncio-processes.md)
