# L-055 · Design a container delivery platform for 500 engineers

> “Every team here has built its own way to get an image to production. After an audit, we can't prove that what runs in production came from reviewed code. Design one delivery platform for 500 engineers in two regions, with Kubernetes and some plain Docker hosts as targets. I want to hear how it proves what's running, how it scales, and what happens when the platform itself is down.”

**ID:** L-055 · **Band:** Lead · **Technology:** Docker · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Security, Reliability · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **A chain of evidence:** reviewed commit → isolated build → digest → signature and provenance → *verified at deployment*. Signing without verifying proves nothing.
- **Separated trust:** teams' code never gets the signing identity, and builds can't deploy.
- **You state the platform's own reliability targets** and design for its failure, including an emergency path.
- **Scale from measured demand:** concurrent builds, pulls during a large restart.
- **Adoption, ownership and phases,** with something useful at each step.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“The audit question gives me the design. For any running container, I want to answer in a minute: which commit, who reviewed it, which build made it, and did anyone go around that? So every step produces evidence tied to the image digest, and the last step refuses images without it.

A developer merges reviewed code. A shared build workflow runs on short-lived, isolated builders. The team controls its Dockerfile and tests, but not the workflow that signs. The builder pushes the image to the registry by digest, with a software bill of materials and provenance, a signed statement of how it was built. The signature uses the workflow's own short-lived identity, so there's no signing key to steal.

Deployment is separate. The build can't deploy. It proposes a change with the new digest, and a deployment controller, with its own permissions, applies it. On Kubernetes, an admission policy checks the signature and the identity that signed. Plain Docker hosts don't have that, so there the deployment agent verifies before it pulls, and nobody else can start containers.

For reliability, I separate two promises. What's *running* mustn't depend on the platform at all. *Deploying* gets a target, say 99.9%. Each region has its own registry copy. And there's an emergency path: a small, tested way to deploy a verified digest when the build system is down. It needs two people, leaves a record and is reviewed the next day.

I'd introduce it in phases: evidence first, then verification that only reports, then blocking. And I'd measure how long a commit takes to reach production, since teams will adopt it if it's faster than what they have.”

</details>

## How it works and why

**What could go wrong, and which control answers it.**

| Threat | Control | Evidence for the auditor |
| --- | --- | --- |
| Unreviewed code | Protected branches, reviews required | Commit and its approvals |
| A build influenced by another build | A new builder for each job, separated caches | Provenance naming the builder |
| Image replaced in the registry | Deploy by digest, tags can't be overwritten | Digest in the deployment record |
| Image built elsewhere | Signature checked against the *expected identity* | Admission decision log |
| Known critical flaw | Scan at build and again daily | Scan result with a date |
| Someone starts a container by hand | No direct access; regular comparison of running and approved digests | Drift report |

The SLSA framework (Supply-chain Levels for Software Artifacts) is a useful way to set the goal. Level 1 means that provenance exists; level 2, that a hosted platform builds and signs it; level 3, that the build platform is hardened, so that one build can't affect another or reach the signing material. I'd aim for level 2 for everyone and level 3 for payment services, instead of level 3 for all at once.

**The architecture.** Blue belongs to teams, purple to the platform, green is where it runs. The amber checks are the only way from one zone to the next.

```mermaid
flowchart LR
  subgraph T["Teams"]
    DEV["Developer"] -->|"pull request + review"| GIT["Repository"]
  end
  subgraph P["Platform (build zone)"]
    GIT -->|"merge starts<br/>shared workflow"| BLD["Isolated builder,<br/>one job each"]
    BLD -->|"tests, scan"| G1{"Build gate"}
    G1 -->|"push by digest +<br/>SBOM + provenance"| R1[("Registry, region 1")]
    G1 -->|"sign with short-lived<br/>workflow identity"| R1
    R1 -->|"replicate image<br/>and signatures"| R2[("Registry, region 2")]
  end
  subgraph D["Deployment zone (other permissions)"]
    G1 -->|"proposes digest"| ENV["Environment repository"]
    ENV -->|"approved change"| CD["Deployment controller"]
    CD --> V{"Verify signature<br/>and signer"}
    V -->|"admission policy"| K8S["Kubernetes clusters"]
    V -->|"agent checks,<br/>then pulls"| DH["Docker hosts"]
  end
  R1 -->|"pull"| K8S
  R2 -->|"pull, or if region 1 fails"| K8S
  R2 -->|"pull"| DH
  BG["Emergency path:<br/>two people, recorded"] -.->|"verified digest only"| CD
  K8S -->|"running digests"| INV["Inventory:<br/>commit, owner, SBOM"]
  DH -->|"running digests"| INV
  classDef team fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef plat fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef gate fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef run fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef em fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class DEV,GIT team
  class BLD,R1,R2,ENV,CD plat
  class G1,V gate
  class K8S,DH,INV run
  class BG em
```

**Why verification has to check *who* signed.** Anyone can sign an image with their own identity. The policy must require the identity of our shared workflow, in our organisation, on a protected branch. “It has a valid signature” isn't enough.

**When the platform is down.**

| What fails | Effect on running services | Effect on deployments | Design |
| --- | --- | --- | --- |
| Build system | None | No new versions; rollback still works | Emergency path uses existing digests |
| Registry in one region | None at first; new nodes can't pull | Slower | Pull from the other region |
| Verification service | None | **Blocked** in production | At least three copies; fail closed in production, open in development |
| Deployment controller | None | Changes wait | Documented manual apply by the platform's on-call |
| Signing service | None | New builds can't be signed | Older signed digests can still be deployed |

Fail closed or open is a business decision. For payments, no deployment is better than an unverified one. I'd ask the service owners to agree on that in advance, not during the outage.

**Sizing builders** (assumptions; measure your own). 500 engineers × 6 builds a day = 3,000 builds. If 25% happen in the busiest two hours, that's 375 an hour. At 8 minutes each, 375 × 8 / 60 = **50 builds at the same time** on average in that period. Starting builds arrive unevenly, so plan for about 80, with automatic scaling and a limit per team, so that one team's 200-job matrix doesn't block everyone.

**Sizing pulls.** Restarting 400 nodes with 3 GB of images each is 1.2 TB. If they all start within ten minutes, that's 2 GB a second. Limit how many nodes restart at once, share layers through common bases, and test the registry with that load.

## Worked example

**Sign, verify, and catch a replaced image.** Real run with Cosign v2.6.1 and a local registry. For an offline lab, I used a key pair and turned off the public transparency log. In production, use short-lived identities, and keep the log check on.

```text
$ cosign sign --yes --tlog-upload=false --key cosign.key 127.0.0.1:15055/shop/orders@sha256:78e0fe4f…
Pushing signature to: 127.0.0.1:15055/shop/orders
$ cosign verify --insecure-ignore-tlog=true --key cosign.pub 127.0.0.1:15055/shop/orders@sha256:78e0fe4f…
The following checks were performed on each of these signatures:
  - The cosign claims were validated
  - The signatures were verified against the specified public key          (exit code 0)
```

Then I pushed a different image to the same tag, `1.0`:

```text
$ cosign verify --insecure-ignore-tlog=true --key cosign.pub 127.0.0.1:15055/shop/orders:1.0
Error: no signatures found                                                 (exit code 10)
```

The signature belongs to the digest, so a moved tag doesn't inherit it. Look at the registry as well:

```text
$ curl -s http://127.0.0.1:15055/v2/shop/orders/tags/list
{"name":"shop/orders","tags":["1.0","sha256-78e0fe4f….sig"]}
```

In this version, signatures are stored as extra tags beside the image. So **replication and clean-up rules have to include them**. If a rule deletes “unknown tags”, valid images fail verification, and deployments stop.

**In production, check the identity:**

```bash
cosign verify \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity-regexp '^https://github\.com/<your-org>/platform-workflows/\.github/workflows/build\.yml@refs/heads/main$' \
  registry.example.com/shop/orders@sha256:<digest>
```

**Phases and exit criteria:**

| Phase | Weeks | What teams get | Continue when |
| --- | --- | --- | --- |
| 1. Shared build | 0–8 | Faster builds, scans, no registry passwords | 10 teams; median commit-to-image under 10 minutes |
| 2. Evidence | 6–14 | Automatic answer to “what's running?” | 90% of production digests linked to a commit |
| 3. Verify, report only | 12–20 | A list of what would be blocked | Under 1% would be blocked by mistake |
| 4. Block in production | 20–30 | Audit finding closed | Emergency path tested twice |
| 5. Old pipelines off | 26–40 | One system to know | Old push credentials removed |

**Ownership.** The platform team owns the workflow, builders, registry and verification, with an on-call rota. Teams own their Dockerfile, tests, fixes and deployments. Security owns the policy's content, and changes it by reviewed pull request, like everyone else.

**Service levels for the platform** (proposals): 99.9% of valid deployment requests accepted each month; 95% of builds start within one minute; a lookup from digest to commit in under a minute; and zero running containers without verified evidence, checked daily.

## What changes if…

**Follow-up:** “An attacker gets control of a developer's laptop and account. With your platform, what can they do, and what stops them?”

<details>
<summary>Worked answer</summary>

They can do what that developer can do: push a branch and open a pull request. Then:

- **They can't push release images,** because only the build workflow's identity can.
- **They can't sign as the platform,** because the identity belongs to the workflow, not to the person.
- **They need a second person to approve the merge.** That's the main control here, so approval has to come from someone else, and new commits have to cancel earlier approvals.
- **They can try to use the build itself.** A pull request can contain a changed Dockerfile that runs code. So pull-request builds get no secrets, no signing identity, and a separate cache from release builds.

What's left: a convincing malicious change that a colleague approves. The platform would build, sign and deploy it correctly. Provenance proves *where it came from*, not that it's harmless. For that, you need careful review for critical paths, gradual rollouts, monitoring, and a quick way back. But the evidence tells us in minutes which digests came from that account, so we know what to roll back.

**Common mistake:** telling the audit that signed images are safe images.

</details>

## Practice and references

**Exercise:** Your verification service rejects everything at 11 p.m. because a certificate has expired. At the same time, a critical fix has to go out. Describe the next 30 minutes, and what you change next week.

<details>
<summary>Answer key</summary>

**Next 30 minutes:** open an incident with one lead. Running services aren't affected, so the pressure is only the fix. Use the emergency path: two people verify the digest and signature by hand with the command-line tool, approve it, deploy that one digest, and record who did what and why. In parallel, renew the certificate. *Don't* turn off verification for the whole cluster. If an exception is unavoidable, limit it to one namespace and one digest, with an automatic end.

**Next week:** renew certificates automatically, and alert 30, 14 and 7 days before they expire. Add a synthetic deployment every few minutes that checks the whole path, so we know before a team does. Practise the emergency path every quarter. And check that the exception really is gone.

</details>

**References**

- Official: [SLSA: Build track basics](https://slsa.dev/spec/v1.2/build-track-basics) — Reading goal: learn what each level promises, and choose a target per service class.
- Official: [Sigstore: Signing overview](https://docs.sigstore.dev/cosign/signing/overview/) — Reading goal: understand identity-based signing without long-lived keys.
- Official: [Sigstore: Verifying signatures](https://docs.sigstore.dev/cosign/verifying/verify/) — Reading goal: see which identity options a policy must check.
- Official: [Docker build attestations](https://docs.docker.com/build/metadata/attestations/) — Reading goal: learn how an SBOM and provenance are attached to an image.
- Official: [NIST SP 800-218, Secure Software Development Framework](https://csrc.nist.gov/pubs/sp/800/218/final) — Reading goal: connect the platform's controls to practices an auditor recognises.
- Study: [SBOM and provenance with GitHub Actions](https://docs.docker.com/build/ci/github-actions/attestations/) — Reading goal: see how little a team has to add, and what `max` provenance can reveal.

**Related:** [P-055 one team's image pipeline](../02-practitioner/P-055-docker-image-pipeline-private-registry.md) · [L-037 the golden path on Kubernetes](L-037-kubernetes-internal-developer-platform-golden-path.md) · [L-013 governing GitHub Actions](L-013-github-actions-governance-for-300-repositories.md) · [S-013 runner isolation](../03-senior/S-013-self-hosted-runner-isolation-design.md)
