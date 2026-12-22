# L-024 · Design Jenkins for 2,000 engineers without a single fragile controller

> “We're staying on Jenkins for at least three more years: regulated builds, deep on-premises integrations. Today one controller runs 3,000 jobs for 2,000 engineers. The UI is slow, the queue backs up every afternoon, and nobody dares upgrade plugins. Design the target architecture and tell me how you'd operate it.”

**ID:** L-024 · **Band:** Lead · **Technology:** Jenkins · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Reliability · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Horizontal split.** Several controllers, divided by business domain or team, with a smaller blast radius each. One giant controller is not the answer.
- **The controller only schedules.** It runs zero executors; builds run on ephemeral agents (for example Kubernetes pods) that are created per build and thrown away.
- **Everything as code**, so many controllers cost little more than one:
  - a controller image with pinned plugins;
  - Configuration as Code (JCasC);
  - jobs from source control;
  - versioned shared libraries.
- **A safe upgrade path:** staging, then canary controllers, then the rest, with rollback by image tag.
- **Operations:**
  - metrics such as queue length, executors and health;
  - backups and restore drills;
  - a central platform team with clear service levels;
  - security: single sign-on (SSO), least-privilege authorisation, and agent-to-controller access control.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd move from one controller to a fleet of identical, code-managed controllers. That's about eight here, one per business domain, sized so each recovers quickly.

**Every controller is built from one image.** Jenkins LTS plus a pinned plugin list, installed at build time, with JCasC for security, clouds, credentials references and global libraries. Jobs come from Git through organisation folders or Job DSL. No controller has hand-made config, so rebuilding one is a deploy, not a project.

**Controllers schedule; they don't build.** Built-in node executors are set to 0, as the Jenkins security docs recommend. Builds run as Kubernetes pods from approved pod templates, created per build. That's what fixes the afternoon queue: agent capacity scales with demand instead of being a fixed pool.

**Upgrades become routine.** A pipeline builds a new controller image monthly, runs a test suite of representative pipelines on a staging controller, then rolls out to a canary controller, then the rest. Rollback is the previous image tag plus a `JENKINS_HOME` snapshot.

**Operations.** Each controller exposes Prometheus metrics. We alert on queue length and wait time, on executors unavailable, on the `JENKINS_HOME` disk, and on health checks. Backups run nightly, with a quarterly restore drill. The platform team owns the fleet with a published support level; domain teams own their pipelines.

**Security.** SSO with group-based matrix authorisation, folder-scoped credentials, and agent-to-controller access control left on.

The trade-off: more controllers means more to operate. That's only affordable because they're identical and code-managed.”

</details>

## How it works and why

**Vertical versus horizontal growth.** The Jenkins scaling guide distinguishes two kinds of growth:
- **vertical:** more jobs, builds and teams on one controller;
- **horizontal:** more controllers for new teams or projects.

It notes that fewer jobs per controller means faster recovery and a longer mean time between failures. It also warns that each controller needs plugin updates, core upgrades and backups. That cost is why the fleet must be automated.

**Controller isolation.** The Jenkins security docs recommend running builds on nodes other than the built-in node: set its executors to 0 and provide agents or clouds. Builds run code from people less trusted than administrators. A build on the controller can read `JENKINS_HOME`, including the files that protect stored secrets.

**Ephemeral agents.** The Kubernetes plugin creates a pod per build from a pod template and deletes it afterwards ([P-023](../02-practitioner/P-023-ephemeral-kubernetes-agents-for-jenkins.md)). That gives clean workspaces, no leftover credentials, and capacity that follows demand within cluster limits. Long-lived static agents remain only for special hardware or on-premises network access.

**Everything as code.**

| Layer | Managed by | Changes through |
| --- | --- | --- |
| Core + plugins | Controller image with a pinned plugin list | Image pipeline: staging, canary, fleet |
| System config, security, clouds | JCasC YAML | Pull request, applied on deploy or reload |
| Jobs | Organisation folders or Job DSL from Git | Repository changes |
| Shared steps | Versioned shared libraries ([P-022](../02-practitioner/P-022-jenkins-shared-libraries.md)) | Library releases with tags |
| Build history, artifacts | `JENKINS_HOME`; large artifacts in an artifact repository | Backups and retention |

**Observability.** The Prometheus metrics plugin exposes an endpoint, `/prometheus/` by default, with series for queue length, executors per label, uptime and health checks. These answer the questions people actually ask:
- why is my build waiting;
- is the controller healthy;
- is the cloud giving us agents.

```mermaid
flowchart LR
  G["Git: plugin list, JCasC,<br/>job definitions, libraries"] -->|"image pipeline"| ST["Staging controller<br/>+ test pipelines"]
  ST -->|"pass"| CA["Canary controller"]
  CA -->|"healthy 1 week"| F["Domain controllers<br/>(×8, 0 executors)"]
  F -->|"pod per build"| K["Kubernetes agents<br/>(ephemeral)"]
  F -->|"static, special cases"| S["On-prem / hardware agents"]
  F -->|"/prometheus/ metrics"| M["Monitoring + alerts"]
  F -->|"nightly"| B["Backups + restore drills"]
  classDef code fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef agent fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef ops fill:#fef3c7,stroke:#d97706,color:#78350f
  class G code
  class ST,CA,F ctrl
  class K,S agent
  class M,B ops
```

The diagram shows changes flowing from Git (purple) through staging and canary to the domain controllers (blue). Those controllers dispatch work to agents (green) and feed monitoring and backups (amber).

**Sizing and splitting.** Split along ownership lines (business domains), not alphabetically, so permissions, credentials and on-call follow the split. Watch per-controller signals such as queue length, UI response and Java heap use. When one grows hot, split again or move teams. Treat controller count as a capacity decision you revisit, not a one-time design.

## Worked example

**A controller built from code with zero executors.** This is a real run: Jenkins 2.580.3 in Docker, lab-only with the setup wizard disabled and bound to `127.0.0.1`.

```text
# plugins.txt
configuration-as-code
prometheus
```

```yaml
# jenkins.yaml (JCasC)
jenkins:
  systemMessage: "team-payments controller (managed by platform; changes via Git)"
  numExecutors: 0
  mode: EXCLUSIVE
  labelString: "controller-do-not-build"
```

```dockerfile
FROM jenkins/jenkins:lts-jdk21
ENV JAVA_OPTS=-Djenkins.install.runSetupWizard=false
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/ref/casc/jenkins.yaml
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY jenkins.yaml /usr/share/jenkins/ref/casc/jenkins.yaml
```

Real output after start-up:

```text
$ curl -s "$J/computer/api/json?tree=computer[displayName,numExecutors]"
{"computer":[{"displayName":"Built-In Node","numExecutors":0}]}
$ curl -s "$J/api/json?tree=description,mode,numExecutors"
{"mode":"EXCLUSIVE","numExecutors":0,"description":"team-payments controller (managed by platform; changes via Git)"}
$ curl -s "$J/pluginManager/api/json?depth=1&tree=plugins[shortName,version]"   # filtered
[('configuration-as-code', '2160.v83dd55ee0c65'), ('prometheus', '886.v7c990f6321f3')]
```

For a production image, pin each plugin to the exact version you tested (for example `prometheus:886.v7c990f6321f3`), so a rebuild produces the same controller.

The Prometheus endpoint was empty at first; it filled after the plugin's 120-second collection period:

```text
$ curl -s $J/prometheus/ | grep -vc '^#'
1430
default_jenkins_executors_available{label="built-in",} 0.0
default_jenkins_executors_defined{label="controller-do-not-build",} 0.0
# other series present: default_jenkins_executors_queue_length, default_jenkins_up,
# default_jenkins_uptime, default_jenkins_quietdown, jenkins_health_check_score
```

The container and images were removed afterwards.

**Starting alerts** (illustrative thresholds to tune per controller):

| Alert | Condition | Why |
| --- | --- | --- |
| Queue backing up | `default_jenkins_executors_queue_length` > 20 for 10 min | Builds waiting; agent cloud may be failing |
| Controller down | `default_jenkins_up` == 0 or scrape fails | Delivery blocked for that domain |
| Home disk | `JENKINS_HOME` volume > 80% | Saves fail when full ([L-022](L-022-jenkins-controller-outage-blocking-releases.md)) |
| Health check | `jenkins_health_check_score` drops from its normal value | One of Jenkins' built-in health checks is failing; check `/manage` |

## What changes if…

**Follow-up:** “One domain team wants their own plugins that no other team uses, and admin rights on their controller. Do you allow it?”

<details>
<summary>Answer</summary>

Plugins: yes, through the same process.

The team proposes the plugin in a pull request to the plugin list. The platform team reviews it for:
- maintenance health;
- security advisories;
- dependencies.

It is then tested on staging like any other plugin. Approved plugins can be enabled per controller through an image variant or optional layer, so one team's needs don't load every controller.

Admin rights: no. Administrator on a Jenkins controller effectively means access to every secret on it, for example through the script console. Instead, give them:
- folder-level permissions to manage their own jobs and credentials;
- a fast path for configuration changes through pull requests to JCasC.

If their needs truly diverge, they get a controller of their own, still built from the standard image.

**Common mistake:** granting admin to unblock a team quickly. It turns a code-managed controller back into a snowflake, and it widens who can read every credential on it.

</details>

## Practice and references

**Exercise:** Build a local Jenkins image with JCasC that sets built-in executors to 0 and installs the Prometheus plugin. Start it, confirm `numExecutors` is 0 through the API, then wait for the metrics endpoint to populate and find the queue-length series.

<details>
<summary>Answer key</summary>

The computer API shows `Built-In Node` with `numExecutors: 0`. `/prometheus/` returns HTTP 200 but is empty until the first collection runs (120 seconds by default). After that it includes `default_jenkins_executors_queue_length` and per-label executor series.

If builds now stay queued forever, that's expected: there are no agents. Add a Kubernetes cloud or a static agent.

Run it locally bound to `127.0.0.1` only; disabling the setup wizard leaves Jenkins unsecured, so never expose it. Remove the container and images afterwards. There are no cloud charges.

</details>

**References**

- Official: [Architecting for scale](https://www.jenkins.io/doc/book/scaling/architecting-for-scale/) — Reading goal: compare vertical and horizontal growth and the cost of maintaining many controllers.
- Official: [Controller isolation](https://www.jenkins.io/doc/book/security/controller-isolation/) — Reading goal: learn why builds shouldn't run on the built-in node and how to set executors to 0.
- Official: [Kubernetes plugin](https://plugins.jenkins.io/kubernetes/) — Reading goal: understand pod templates and per-build agents.
- Official: [Prometheus metrics plugin](https://plugins.jenkins.io/prometheus/) — Reading goal: find the endpoint and the metrics it exposes.
- Official: [Configuration as Code plugin](https://plugins.jenkins.io/configuration-as-code/) — Reading goal: manage controller configuration in YAML.
- Study: [Plugin installation manager tool](https://github.com/jenkinsci/plugin-installation-manager-tool) — Reading goal: pin plugin versions in a file at image build.

**Related:** [S-022 Jenkins controller recovery with JCasC](../03-senior/S-022-jenkins-controller-recovery-with-jcasc.md) · [S-023 Jenkins security model](../03-senior/S-023-jenkins-security-model.md) · [L-022 Jenkins controller outage](L-022-jenkins-controller-outage-blocking-releases.md)
