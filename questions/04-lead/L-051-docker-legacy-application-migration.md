# L-051 · Containerise 180 legacy applications: which ones, in what order, and which never?

> “The CIO has announced that ‘everything will run in containers in 18 months’. We have 180 applications: some Java, some .NET, a few vendor products, and some nobody wants to touch. You've been asked to lead it. How do you decide what gets containerised and what doesn't, how do you sequence it, and what do you tell the CIO about that promise?”

**ID:** L-051 · **Band:** Lead · **Technology:** Docker · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Cost, Reliability · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **Containers are a means.** You ask which business result is wanted, and turn “everything” into a measurable goal.
- **You're willing to say no.** Some applications should be retired, replaced or left on virtual machines (VMs).
- **Clear decision rules** that teams can check, not a meeting for each application.
- **Sequence by learning and risk:** a pilot, then a paved road, then waves, with exit criteria and rollback.
- **You count the running costs:** two platforms for a while, training, and who gets paged afterwards.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd start by asking the CIO what should be better in 18 months: faster releases, fewer servers, leaving a data centre, or getting off unsupported operating systems? ‘100% in containers’ is a count of packaging, not a result. I'd propose something like this: every application has a decided destination within three months, and the ones that benefit are moved within 18.

First, an inventory with data, not opinions: owner, release frequency, operating system, where it keeps state, dependencies, licence and support terms, and its planned end date. Then simple rules. If it's being retired, we don't touch it. If it needs its own kernel module, or the vendor doesn't support containers, it stays on a VM. If it changes twice a year and works, there's little to gain. The rest are candidates.

For candidates, I'd separate ‘ready now’ from ‘ready after fixes’. The usual fixes are local files, configuration on the server, fixed IP addresses, and sessions in memory.

Then sequence. Two or three pilots, representative but not critical, so we build the paved road: base images, a pipeline, logging and a runbook. Then waves of ten to fifteen, grouped by technology, so each wave reuses the last one's patterns. Each application has a parallel run, a traffic shift, a rollback point and a date for switching off the old server. That last step matters: savings start when the old servers go.

I'd report outcomes monthly: old servers switched off, lead time, incidents after migration, and cost of both platforms. And there's a stop rule: if two waves miss their exit criteria, we pause and fix the road, not push harder.”

</details>

## How it works and why

**The destination comes first.** AWS's migration guidance lists seven strategies: retire, retain, rehost, relocate, repurchase, replatform and refactor. Putting an application into a container with small changes is *replatforming*. The guidance also advises against refactoring during a large migration, because it combines two risky projects.

**What containerising does and doesn't do.**

| It helps with | It doesn't fix |
| --- | --- |
| The same package from test to production | Slow, coupled architecture |
| Quick, repeatable deploys and rollback | Missing tests |
| Several runtimes on one host, higher density | Manual database changes |
| Separating the app from the host's operating system | An unsupported runtime: old Java in a container is still old Java |

The last row matters for reporting: security must know that containerising is not patching.

The diagram is the decision path every application goes through. Grey ends stay out of the programme, green ones go in.

```mermaid
flowchart TD
  A["Application in the inventory"] --> R{"Being retired or<br/>replaced within 18 months?"}
  R -->|"yes"| RT["Retire: no investment"]
  R -->|"no"| K{"Kernel module, special hardware,<br/>or no vendor support?"}
  K -->|"yes"| VM["Keep on a VM,<br/>patched and automated"]
  K -->|"no"| V{"Clear benefit?<br/>releases, scaling, OS exit"}
  V -->|"no"| VM
  V -->|"yes"| B{"Blockers: local state, server config,<br/>fixed IPs, in-memory sessions"}
  B -->|"none"| NOW["Containerise now"]
  B -->|"some"| FIX["Fix first on the VM,<br/>then containerise"]
  FIX -->|"blockers removed"| NOW
  NOW -->|"parallel run, shift traffic"| DONE["Old server off:<br/>only now it counts"]
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef out fill:#e5e7eb,stroke:#4b5563,color:#111827
  classDef work fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef go fill:#dcfce7,stroke:#15803d,color:#14532d
  class A,R,K,V,B q
  class RT,VM out
  class FIX work
  class NOW,DONE go
```

**Fix blockers before the move, on the old platform.** Moving session data to a shared store can be done and tested on the VM. Then the container step changes only the packaging. If something breaks, you know which change caused it.

**For large monoliths, replace parts gradually.** With the strangler fig pattern, a façade in front sends some requests to new services and the rest to the old system. It's slower per application, but each step can be undone. Use it only where the business needs the *architecture* to change.

**Ownership after the move.** An application team that never operated containers now has an image to patch and new failure modes. Agree in writing who rebuilds the image when the base changes, who's paged, and what the platform team supports. Without this, the platform team slowly inherits 180 applications.

## Worked example

**Rules as code.** I wrote the decision path as a short script and ran it on five fictional applications, so anyone can dispute a rule instead of a result:

```python
def decide(a):
    if a["retiring"] == "yes":
        return "retire", "don't spend money on it"
    if a["kernel_module"] == "yes" or a["vendor_support"] == "no":
        return "keep on VM", "kernel module" if a["kernel_module"] == "yes" else "vendor won't support containers"
    blockers = []
    if a["state"] == "local-files":
        blockers.append("move local files to shared storage")
    if a["config"] != "env":
        blockers.append("take configuration out of the image")
    if int(a["deploys_per_year"]) < 4 and not blockers:
        return "keep on VM", "rarely changes, little to gain"
    return ("containerise after fixes", "; ".join(blockers)) if blockers else ("containerise now", "good pilot")
```

```text
hr-portal      retire                    don't spend money on it
quote-api      containerise now          good pilot
billing-batch  containerise after fixes  move local files to shared storage; take configuration out of the image
plant-gateway  keep on VM                kernel module
erp-suite      keep on VM                vendor won't support containers
```

**Collect the facts, don't ask for them.** On a Linux server, for two weeks including a month-end:

```bash
sudo ss -tunap                                          # who talks to whom, and hard-coded addresses
sudo find /opt/app /var/lib/app -type f -mtime -14      # files the app really writes
sudo crontab -l -u app; systemctl list-timers           # forgotten scheduled jobs
```

**What a wave looks like** (all figures are assumptions for planning):

| Phase | Months | Scope | Exit criteria |
| --- | --- | --- | --- |
| Discover | 0–3 | All 180 | 95% have an owner and a decided destination |
| Pilot | 2–5 | 3 applications | A new team can follow the documentation without our help; rollback practised |
| Waves 1–3 | 5–11 | 40, by technology | Error rate and p95 latency no worse than before for two weeks; old servers off |
| Waves 4–6 | 11–18 | 45, including blockers fixed | Same, plus on-call handed over |
| Remaining | — | About 60 retire or are replaced, 32 stay on VMs | Named owner and a review date for each |

That's 3 + 40 + 45 = 88 containerised, 60 retired and 32 kept: 180 decided. It's a better answer than “180 containerised”, because each number has a reason.

**What I'd write to the CIO:**

> By month 18, all 180 applications will have a completed or scheduled outcome. We expect about half to run in containers, a third to be switched off, and the rest to stay on patched virtual machines because containers would add cost without benefit. We will report servers switched off, release lead time and incidents each month. We need a decision from you on the 12 applications without an owner.

## What changes if…

**Follow-up:** “Six months in, two waves are late. A business unit head says the migration caused their worst outage of the year and wants out. What do you do?”

<details>
<summary>Worked answer</summary>

Take the outage seriously first. I'd run a blameless review with their team and share the result. If our path caused it (say, a missing memory limit or a health check that was too strict), we fix that in the shared template before any other team moves.

Then I'd use the stop rule and pause new waves. Two late waves usually mean one of these:
- **The road isn't finished.** Teams need the platform team's help each time. Fix the documentation and automation.
- **The readiness check was too optimistic.** Hidden blockers appear during the move. Go back to discovery for the next wave.
- **Teams don't have time.** The migration competes with their own roadmap. That's a decision for leadership, not something I can solve with pressure.

For that business unit, I'd offer to return their application to the old platform until we meet criteria they agree with. That's why the rollback point exists. An exception with a date is better than a silent boycott.

**Common mistake:** protecting the 18-month date by lowering the exit criteria. The count goes up, both platforms stay alive, and costs rise, because no old server can be switched off.

</details>

## Practice and references

**Exercise:** Decide and justify: (1) a 2012 Java application that writes PDF files to a local folder, 30 releases a year; (2) a vendor's Windows product with a hardware licence key; (3) an internal wiki used daily that hasn't changed in three years, on an operating system that loses support in six months; (4) a monolith that the business wants to split up.

<details>
<summary>Answer key</summary>

1. **Containerise after fixes.** Move the PDFs to object storage or a shared volume first, on the VM. Frequent releases mean a real benefit. Also plan a supported Java version.
2. **Keep on a VM,** or ask whether the vendor has a hosted version.
3. **Act because of the operating system, not for the container.** First consider replacing it with a hosted wiki. If it stays, containerising is one way to separate it from the host, but its own runtime still has to be supported.
4. **Containerise the monolith as it is, if that gives a benefit,** and split it separately, piece by piece, with a façade. Don't combine both in one project.

</details>

**References**

- Official: [About the migration strategies](https://docs.aws.amazon.com/prescriptive-guidance/latest/large-migration-guide/migration-strategies.html) — Reading goal: learn the seven strategies, and why refactoring is discouraged in a large migration.
- Official: [Strangler Fig pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig) — Reading goal: see the façade approach, and when it isn't suitable.
- Official: [NIST SP 800-190, Application Container Security Guide](https://csrc.nist.gov/pubs/sp/800/190/final) — Reading goal: note how the organisation's processes must change along with the technology.
- Official: [Docker: building best practices](https://docs.docker.com/build/building/best-practices/) — Reading goal: use “create ephemeral containers” and “decouple applications” as readiness checks.
- Study: [The Twelve-Factor App](https://12factor.net/) — Reading goal: turn configuration, processes and logs into questions for your inventory.

**Related:** [F-052 container or VM](../01-foundations/F-052-docker-image-container-or-virtual-machine.md) · [L-023 sequencing a decommission](L-023-decommission-jenkins-migration-sequencing.md) · [L-040 push configuration or immutable images](L-040-ansible-push-config-versus-immutable-images.md) · [L-052 governing base images](L-052-docker-base-image-governance.md)
