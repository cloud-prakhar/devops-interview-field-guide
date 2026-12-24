# L-052 · Forty teams, sixty different base images: standardise them

> “We found more than sixty different base images across forty teams, including one from a personal Docker Hub account and several that are past end of life. Design the standard: which base images exist, who maintains them, how teams get updates, and how you enforce it. But the last central team that tried this became a bottleneck, and everyone worked around it. How is yours different?”

**ID:** L-052 · **Band:** Lead · **Technology:** Docker · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Security · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **A small catalogue with a service promise,** not a list of rules: owner, update schedule, support dates.
- **Updates reach running applications.** A patched base helps nobody until the applications are rebuilt and deployed.
- **You enforce facts, not labels,** and can check where an image really came from.
- **Exceptions are normal:** quick to get, with an owner and an expiry date.
- **You design against the bottleneck:** automation, contributions from teams, and measuring adoption.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd run this as a product. The teams went around the last one because it was slower than Docker Hub, so ours has to be the easiest choice.

The catalogue is small: one minimal base, plus variants for the runtimes we really use, maybe Java, Node.js, Python, .NET and one for static binaries. Each has a build version with tools and a runtime version without. They're non-root by default, with our certificates and labels. The inventory tells me which ones: if five runtimes cover 90% of the teams, I start with those.

We'd have to decide whether to build or buy. Hardened images from a vendor or an open project may be better maintained than ours. Then our work is to mirror, add certificates and test, not to maintain a distribution.

Every base image is rebuilt weekly and for critical fixes, tested, signed and published with a dated tag, plus a moving major-version tag. Then the most important part: a bot opens an update pull request in every repository that uses it. If the tests pass, the team merges it, or it's merged automatically for low-risk services. I measure the time from a base fix to production, not to the registry.

For enforcement, I'd start by reporting only. We compare the image's actual layers with our approved bases, because labels can say anything. After a quarter, new services must comply; existing ones get a date. Exceptions take one form and one day, and they expire.

And teams can contribute. If a team needs a new variant, they can propose it with an owner. We review it; we don't have to write it.”

</details>

## How it works and why

**Why sixty bases are a problem.**

- A vulnerability in a base means sixty separate investigations.
- Layers aren't shared, so hosts and registries store and transfer more.
- An image from a personal account can change or disappear, or contain anything.
- Every team solves certificates, time zones and users again.

**The catalogue as a contract.**

| Element | Promise |
| --- | --- |
| Contents | Minimal packages, non-root user with a fixed ID, company certificates, standard labels |
| Tags | `python:3.13-2026.12.24` never changes; `python:3.13` moves to the newest one |
| Schedule | Rebuilt weekly; critical fixes within 24 hours of an upstream fix |
| Support | End date published, at least six months' notice, always before upstream support ends |
| Evidence | Software bill of materials (SBOM), provenance and signature for each build |
| Help | One channel, one owner, a public list of known problems |

**Digest or moving tag in a team's Dockerfile?** Use both: `FROM registry.example.com/base/python:3.13@sha256:…`. The digest makes builds repeatable, and the bot updates it. A moving tag alone gives silent changes. A digest alone, without a bot, gives a base that's never patched.

**The flow.** Blue is the platform team, green the application teams, amber the control points. The dashed line is what makes it a product: feedback changes the catalogue.

```mermaid
flowchart LR
  UP["Upstream image<br/>pinned by digest"] -->|"weekly, or critical fix"| BB["Build, test, scan base"]
  BB -->|"sign, SBOM, dated tag"| RG[("base/ in the registry")]
  RG -->|"bot: pull request with new digest"| APP["40 teams' repositories"]
  APP -->|"tests pass, merge"| CI["Application build"]
  CI -->|"compare layers with<br/>approved bases"| CK{"Approved and<br/>not expired?"}
  CK -->|"yes"| PR["Deploy"]
  CK -->|"no, valid exception"| PR
  CK -->|"no"| MSG["Clear message:<br/>which base to use"]
  MSG -->|"fix or ask, one day"| APP
  APP -.->|"requests, contributed variants"| BB
  classDef plat fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef team fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ctl fill:#fef3c7,stroke:#d97706,color:#78350f
  class UP,BB,RG plat
  class APP,CI,PR team
  class CK,MSG ctl
```

**Build or buy?**

| | Build your own from a distribution | Use hardened images from a provider |
| --- | --- | --- |
| Control | Full | Limited to the options offered |
| Work | You follow every upstream fix | Mirroring, testing, a contract |
| Fits | Unusual needs, disconnected sites | Common runtimes, small platform team |

Docker's Hardened Images, for example, have a free community edition, and paid editions that add a contractual time for critical fixes. Whichever you choose, keep the images in your own registry, so an outside outage or licence change doesn't stop your builds.

**Roll-out.**

| Quarter | Step | Continue when |
| --- | --- | --- |
| 1 | Inventory, three bases, five volunteer teams | They'd choose it again; one critical fix has gone all the way to production |
| 2 | Bot for all repositories; report only | 50% of images on an approved base |
| 3 | Required for new services | Exceptions answered within one working day |
| 4 | Required everywhere, except for dated exceptions | 95% approved; median fix-to-production time under 7 days |

## Worked example

**Check the ancestry, not the label.** An image built from a base begins with exactly the base's layers. This script compares them (real run, Docker Engine 29.1.3):

```python
import json, subprocess, sys

def layers(image):
    out = subprocess.run(["docker", "image", "inspect", image], check=True, capture_output=True, text=True).stdout
    return json.loads(out)[0]["RootFS"]["Layers"]

bases = {b: layers(b) for b in ("base/python:2026.12", "base/python:2026.11")}   # newest first
current = next(iter(bases))
for app in sys.argv[1:]:
    ls = layers(app)
    match = next((b for b, bl in bases.items() if ls[:len(bl)] == bl), None)
    state = "OK" if match == current else "STALE" if match else "NOT ON AN APPROVED BASE"
    print(f"{app:18} {match or '-':22} {state}")
```

```text
$ python3 lineage.py orders:1 billing:1 reports:1
orders:1           base/python:2026.12    OK
billing:1          base/python:2026.11    STALE
reports:1          -                      NOT ON AN APPROVED BASE

$ docker image inspect -f '{{json .Config.Labels}}' reports:1
{"org.opencontainers.image.base.name":"base/python:2026.12"}
```

`reports:1` was built from Alpine, but its label claims our base. A check on labels alone would have accepted it. In a registry, do the same with the manifests, so nothing has to be pulled.

One limit: a build that squashes layers, or copies only an app into `scratch`, won't match. Those need a different rule, such as signed provenance that names the base.

**Measures for the monthly review** (illustrative):

| Measure | Start | After three quarters | Why |
| --- | ---: | ---: | --- |
| Distinct base images | 63 | 9 | Fewer things to patch |
| Images on an approved base | 12% | 88% | Adoption |
| Median days from base fix to production | 74 | 6 | **The one that reduces risk** |
| Open exceptions / expired ones | — | 11 / 0 | Shows if the process is honest |
| Teams that say it saves them time | — | 31 of 40 | Early warning of workarounds |

## What changes if…

**Follow-up:** “One Friday, your new base image breaks TLS connections for 25 services, because it removed an old protocol. How do you handle it, and does it end the trust in the programme?”

<details>
<summary>Worked answer</summary>

**Now:** stop the bot and move the major-version tag back to the previous dated version. Because each build keeps its digest, teams that merged can revert one line and deploy. I'd announce it in one channel, with the exact revert, and lead the incident ourselves, because our change caused it.

**Then:** find out who really needs the old protocol. Removing it may be right for security, but not as a surprise.

**Prevention:**
- **Rings.** New bases go to our own services first, then volunteers, then everyone, with a few days between. Critical security fixes go faster, but still through the first ring.
- **Compatibility tests** in the base's own pipeline, including TLS to our known old partners.
- **Say what kind of change it is.** Removing something means a new major variant with a migration note, not a weekly rebuild.

Trust depends less on never failing than on what happens next: a quick revert, an honest review, and a visible change to the process.

**Common mistake:** reacting with a manual approval board for each base update. That slows the security fixes, and rebuilds the bottleneck we wanted to avoid.

</details>

## Practice and references

**Exercise:** A data science team wants an exception: their GPU image is 9 GB, comes from a hardware vendor, and runs as root. Write the exception: what do you accept, what do you require, and when does it end?

<details>
<summary>Answer key</summary>

- **Accept:** the vendor's base, because drivers and libraries have to match, and its size.
- **Require:** mirrored in our registry and pinned by digest; an SBOM and scanning like every other image; a non-root user added in the team's own layer, or a written reason why not; no internet-facing use; separate hosts, since GPU containers need device access.
- **Owner:** a named person in the data science team. They follow the vendor's releases.
- **Ends:** in six months, with a review. If a second team asks for the same thing, it's no longer an exception, and we should consider a supported GPU variant.

</details>

**References**

- Official: [Create a base image](https://docs.docker.com/build/building/base-images/) — Reading goal: see the options from `scratch` to a full distribution.
- Official: [Building best practices: choosing and pinning base images](https://docs.docker.com/build/building/best-practices/) — Reading goal: compare tags and digests, and read why pinning needs automated updates.
- Official: [Docker Hardened Images](https://docs.docker.com/dhi/) — Reading goal: compare what each edition promises, as input to a build-or-buy decision.
- Official: [NIST SP 800-190, Application Container Security Guide](https://csrc.nist.gov/pubs/sp/800/190/final) — Reading goal: read the image risks and countermeasures, especially untrusted images.
- Study: [Docker Scout policy evaluation](https://docs.docker.com/scout/policy/) — Reading goal: see examples of supply-chain rules you can check automatically.

**Related:** [L-019 golden machine images](L-019-golden-image-pipeline-and-cis-hardening.md) · [L-053 a critical vulnerability in hundreds of images](L-053-docker-critical-vulnerability-across-images.md) · [L-037 the golden path](L-037-kubernetes-internal-developer-platform-golden-path.md)
