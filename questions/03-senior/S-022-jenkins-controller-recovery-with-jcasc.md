# S-022 · Design a Jenkins controller you can rebuild in minutes

> “Our Jenkins controller's disk died last month. We had no recent backup, and it took three days to rebuild jobs, plugins and credentials by hand. Design the controller so that losing it costs us less than an hour.”

**ID:** S-022 · **Band:** Senior · **Technology:** Jenkins · **Style:** Architecture · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Also:** Kubernetes · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You separate the controller's state into parts with different recovery strategies:
  - **configuration**, rebuilt from code with Jenkins Configuration as Code (JCasC);
  - **plugins**, pinned in an image;
  - **jobs**, defined by Jenkinsfiles in repositories;
  - **credentials**, from an external secret store;
  - **build history and artifacts**, backed up or treated as disposable.
- You know which files matter in `$JENKINS_HOME`, and that `secrets/master.key` must be handled apart from normal backups.
- You set **recovery objectives**: how long a rebuild may take (recovery time objective, RTO) and how much history you can lose (recovery point objective, RPO). You prove them with a **restore drill**.
- You keep builds off the controller, using ephemeral agents, so the controller holds little that matters.
- You know the limits: open-source Jenkins runs one controller per `$JENKINS_HOME`, so recovery speed matters more than failover.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd make the controller cattle, not a pet, by moving each kind of state somewhere recoverable.

Plugins: a controller image built from the official Jenkins LTS image, with a `plugins.txt` of pinned versions installed by `jenkins-plugin-cli`. Upgrades are a pull request and a new image tag, tested on a staging controller first.

System configuration: JCasC. A `jenkins.yaml` in Git describes security, agents, clouds and tool settings, and the image or a mounted volume points `CASC_JENKINS_CONFIG` at it. Secrets in that file are variables, resolved from Kubernetes secrets or Vault, never written in.

Jobs: no hand-made jobs. Organization or multibranch folders discover repositories and their Jenkinsfiles; anything else is created by a Job DSL seed job that's also in Git.

Credentials: from an external store through a credentials provider plugin, so they're not tied to this controller's `master.key`.

What's left is build history, logs and artifacts in `$JENKINS_HOME`. I'd keep artifacts in an artifact store, and snapshot the persistent volume daily for history. If the volume is lost, a new controller from image plus JCasC is up in minutes with every job; only history is lost back to the last snapshot.

Then I'd prove it: a quarterly drill that starts a controller from scratch in a test namespace and runs a pipeline. In a local test, a fresh container from such an image was serving its configured state in about ten seconds.”

</details>

## How it works and why

**What lives in `$JENKINS_HOME`.** The official backup guide lists:
- configuration files (`config.xml` and plugin `*.xml`);
- `jobs/` with job configuration and build records;
- plugin packages (`plugins/*.jpi`, `*.hpi`);
- `secrets/`.

Workspaces don't need backing up: a clean checkout recreates them. Unpacked plugin directories are repopulated on restart. Build artifacts can be very large and may belong in an artifact store instead.

**The controller key.** Credentials are encrypted with keys in `secrets/`: `hudson.util.Secret` encrypts data such as `credentials.xml`, and `master.key` encrypts `hudson.util.Secret`. The backup guide says never to include the controller key in normal backups. Back up `master.key` separately and store it as securely as an SSH private key, because anyone with your backups *and* that key can decrypt every stored credential. Losing it means stored credentials can't be recovered. Pulling credentials from an external store removes most of this dependency.

**JCasC.** The Configuration as Code plugin reads YAML from the path or URL in `CASC_JENKINS_CONFIG`. A folder is searched recursively for `.yml` and `.yaml` files. Values like `${ADMIN_PASSWORD}` are resolved at load time from secret sources such as Docker or Kubernetes secrets, HashiCorp Vault or environment variables (not recommended for secrets). The plugin can export the current configuration, which helps when converting an existing controller.

**Plugins as code.** The plugin installation manager tool (`jenkins-plugin-cli`) installs plugins and their dependencies from a `plugins.txt` file with pinned versions. Baking them into the image means a new controller starts with exactly the tested set, instead of downloading whatever is newest.

**Pipelines and restarts.** Jenkins Pipelines are durable: they can survive planned and unplanned controller restarts, picking up where they left off if the agents and `$JENKINS_HOME` are still there. A controller rebuilt on a new, empty volume loses running builds, so a full rebuild means re-running them.

**Why not active-active?** One `$JENKINS_HOME` is used by one running controller. The Jenkins scaling docs mention high availability only in passing; their recovery advice is backups and a defined controller to roll back to. For most teams, the practical goal is fast, rehearsed recovery plus splitting large installations into several controllers, so one failure doesn't stop everyone.

The diagram shows where each kind of state comes from on a rebuild. Blue is code in Git, purple is external state, green is the new controller.

```mermaid
flowchart LR
  G1["Git: Dockerfile +<br/>plugins.txt (pinned)"] -->|"CI builds image"| IMG["Controller image"]
  G2["Git: jenkins.yaml<br/>(JCasC)"] -->|"CASC_JENKINS_CONFIG"| C["New controller"]
  IMG -->|"deploy"| C
  S["Secret store<br/>(Vault / Kubernetes)"] -->|"${VAR} resolution,<br/>credentials provider"| C
  R["Service repos<br/>with Jenkinsfiles"] -->|"org folder scan"| C
  V["Volume snapshot<br/>(build history)"] -.->|"optional restore"| C
  C -->|"pods per build"| A["Ephemeral agents"]
  classDef git fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ext fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef run fill:#dcfce7,stroke:#15803d,color:#14532d
  class G1,G2,R git
  class S,V ext
  class IMG,C,A run
```

## Worked example

A minimal controller image and JCasC file, tested locally with Docker (Jenkins 2.580.3 LTS on JDK 21; the password is a throwaway test value).

```dockerfile
FROM jenkins/jenkins:lts-jdk21
ENV JAVA_OPTS=-Djenkins.install.runSetupWizard=false
ENV CASC_JENKINS_CONFIG=/var/jenkins_home/casc
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc/ /var/jenkins_home/casc/
```

`plugins.txt` listed only `configuration-as-code` for the test. In production, pin every plugin as `name:version`.

```yaml
# casc/jenkins.yaml
jenkins:
  systemMessage: "Rebuilt from code: ${INSTANCE_NAME}"
  numExecutors: 0                       # no builds on the controller
  securityRealm:
    local:
      allowsSignup: false
      users:
        - id: admin
          password: ${ADMIN_PASSWORD}   # resolved at load time, never committed
  authorizationStrategy:
    loggedInUsersCanDoAnything:
      allowAnonymousRead: false
unclassified:
  location:
    url: "http://localhost:8080/"
```

Real output from starting a fresh container with an empty home directory:

```text
$ docker run -d -p 127.0.0.1:18080:8080 -e INSTANCE_NAME=ci-test -e ADMIN_PASSWORD=... casc-demo
login page: 200 after ~9s
$ curl -s -u admin:... 'http://127.0.0.1:18080/api/json?tree=description,numExecutors'
{"_class":"hudson.model.Hudson","numExecutors":0,"description":"Rebuilt from code: ci-test"}
anonymous /api/json -> 403
```

The new home directory also had a newly generated `secrets/master.key`. Any credentials encrypted by the old controller could not be decrypted here. That's why credentials should come from an external provider, or the old `master.key` must be restored from its separate, secure backup.

Recovery objectives for the design: rebuild RTO under 30 minutes (image pull, JCasC load, folder scans); RPO for configuration is zero (it's in Git); RPO for build history is 24 hours (daily volume snapshot), which the teams agreed to.

## What changes if…

**Follow-up:** “Teams still click ‘Configure’ in the UI and change settings that JCasC then overwrites on the next restart, or worse, the changes survive only until someone rebuilds. How do you stop configuration drift?”

<details>
<summary>Answer</summary>

Make Git the only way to change the controller:

- Restrict Overall/Administer to the platform team; other users get folder-level permissions only.
- Reload JCasC on merge, through its reload endpoint or a controller redeploy, so Git is applied quickly and consistently.
- Run a scheduled job that exports the live configuration and diffs it against Git, raising an alert on drift.
- Put a system message on the controller: “configuration is managed in <repository>”.

**Common mistake:** keeping `$JENKINS_HOME` backups as the only recovery plan. A full-home restore brings back the same unknown, hand-edited state, including drift and plugin versions nobody recorded. It's useful for build history, not as a replacement for configuration as code.

</details>

## Practice and references

**Exercise:** Build a Jenkins image with `configuration-as-code` and a JCasC file that sets a system message and disables anonymous read. Start it, check the message and anonymous access, then delete the container and start a new one from the same image. What survived, and what didn't?

<details>
<summary>Answer key</summary>

The system message, security realm, authorization and executor count come back identically, because they come from the image and YAML. Anything created through the UI in the first container (a job, a credential, a user setting), and the first container's `master.key`, are gone, because they lived only in its home directory. That's the line between “rebuilt from code” and “restored from backup”. Running locally with Docker costs nothing; remove the containers and image afterwards.

</details>

**References**

- Official: [Backing-up/Restoring Jenkins](https://www.jenkins.io/doc/book/system-administration/backing-up/) — Reading goal: learn which files to back up, and why the controller key is kept apart.
- Official: [Configuration as Code plugin](https://github.com/jenkinsci/configuration-as-code-plugin) — Reading goal: use `CASC_JENKINS_CONFIG`, secret sources and export.
- Official: [Plugin installation manager tool](https://github.com/jenkinsci/plugin-installation-manager-tool) — Reading goal: pin plugins with `plugins.txt`.
- Official: [Architecting for scale](https://www.jenkins.io/doc/book/scaling/architecting-for-scale/) — Reading goal: plan backups, controller rollback and distributed builds.
- Official: [Pipeline](https://www.jenkins.io/doc/book/pipeline/) — Reading goal: understand what “durable” pipelines survive.
- Study: [Official Jenkins Docker image](https://github.com/jenkinsci/docker) — Reading goal: build a custom controller image.

**Related:** [P-023 ephemeral Kubernetes agents for Jenkins](../02-practitioner/P-023-ephemeral-kubernetes-agents-for-jenkins.md) · [P-022 Jenkins shared libraries](../02-practitioner/P-022-jenkins-shared-libraries.md)
