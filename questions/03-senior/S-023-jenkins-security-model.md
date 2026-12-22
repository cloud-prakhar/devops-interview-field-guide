# S-023 · The Jenkins security model: who can really do what

> “A developer who could only configure jobs in one folder printed the production deploy key and listed files on the Jenkins controller. Nobody gave them admin rights. Explain the Jenkins security model, which permissions are effectively admin, and how you'd lock it down.”

**ID:** S-023 · **Band:** Senior · **Technology:** Jenkins · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Security, Architecture · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You know that anyone who controls what a build runs can use everything that build can reach. That includes people with **Job/Configure**, Jenkinsfile authors, and authors of build scripts and test code.
- You know builds on the **built-in node** run with the controller's own file access, so they can read `$JENKINS_HOME`, including encrypted credentials and keys.
- You know which permissions are near-admin:
  - **Overall/Administer** (script console, plugin installs);
  - **Job/Configure**, which implies **Run/Replay**;
  - credential access through **scopes**.
- You can lay out the layers that limit damage:
  - no executors on the controller;
  - agent-to-controller access control;
  - folder-scoped credentials;
  - Groovy sandbox and script approval;
  - CSRF protection (cross-site request forgery);
  - matrix or role-based authorization;
  - no anonymous read.
- You treat credentials as **exposed to anyone who can change a build that uses them**. Masking in logs is not protection.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“In Jenkins, control over a build is control over what that build can reach. Someone with Job/Configure can change the steps; a Jenkinsfile author can change the pipeline; Replay, which Job/Configure implies, runs an edited pipeline without a commit. So whatever credentials that job can bind, that person can use and print, encoded so log masking doesn't catch it.

How they reached the controller's files: the job probably ran on the built-in node. Builds there have the same file access as the Jenkins process, so they can read `$JENKINS_HOME`, including the `secrets` folder. The fix is zero executors on the controller and all builds on agents.

Then I'd tighten the layers:
- Permissions: matrix or role-based authorization per folder. Very few people get Overall/Administer, because the script console runs arbitrary Groovy on the controller; it has no limits.
- Credentials: scoped to the folder that needs them, never global for production. Production deploy credentials live in a folder whose jobs come only from protected branches, ideally with an approval step.
- Script security: Pipeline and Job DSL run in the Groovy sandbox; admins approve signatures rarely, and never broad ones.
- Agent-to-controller access control is always on in current Jenkins, which stops a compromised agent from commanding the controller.
- No anonymous read, and keep CSRF protection on.

I'd also check how this happened: audit who has Job/Configure on that folder and which credentials it can see.”

</details>

## How it works and why

**Who controls a build.** Jenkins' controller isolation guide points out that what happens during a build is often controlled by people less trusted than a Jenkins administrator:
- users with Job/Configure;
- authors of build scripts such as `pom.xml` or a `Makefile`;
- authors of code and tests the build runs.

Anyone in that list can run commands with the build's access: its agent, its workspace, its bound credentials.

**The built-in node.** Out of the box, Jenkins runs builds on the built-in node, to make getting started easy. The docs say any build there has the same access to the controller's file system as the Jenkins process, and strongly advise running builds only on agents. On the controller's file system sit `$JENKINS_HOME/secrets` (including `master.key`), `credentials.xml`, and every job's configuration.

**Agents and the controller.** The controller and its agents form one distributed process. An agent can ask the controller for information and to run some commands. Agent → Controller Access Control limits what agents may request, so a hijacked agent can't take over the controller. It's always enabled since Jenkins 2.326.

**Permissions that are bigger than they look.**

| Permission | Why it's powerful |
| --- | --- |
| Overall/Administer | Script console runs any Groovy on the controller; plugin installs; the docs say there are no limits to what administrators can do |
| Job/Configure | Change build steps; implies Run/Replay, so you can run an edited Pipeline script without a commit |
| Job/Build with parameters | Can steer a build if parameters reach shell commands unquoted |
| Credentials/UseItem (with Global scope) | Use any global credential in jobs you can run |

**Credential scopes.** Credentials stored at the root of Jenkins have a scope:
- **System** credentials are used by Jenkins itself, for example to launch agents, and are *not* available to jobs.
- **Global** credentials are available to their context and every child, which at the root means every job.

Credentials stored in a folder are available only to jobs in that folder. So production credentials belong in the production folder, not at the root.

**Masking is not protection.** `withCredentials` masks the exact secret string in the console log. A build that base64-encodes it, splits it, or sends it over the network isn't stopped. Masking prevents accidents, not misuse.

**Script security.** Pipelines and other user-provided Groovy run in a sandbox that blocks unsafe internal APIs. When a script needs a blocked method, an administrator can approve it under In-process Script Approval. Broad approvals, for example on `java.io.File` or `Jenkins.instance`, undo the sandbox.

**CSRF.** Jenkins requires a crumb (anti-CSRF token) for state-changing requests made with a session or password. Requests authenticated with an API token are exempt, which is why automation should use tokens.

The diagram shows the trust boundaries. Red is high trust, purple is medium, green is low.

```mermaid
flowchart LR
  ADM["Admins:<br/>Overall/Administer"] -->|"script console,<br/>plugins"| CTRL["Controller<br/>$JENKINS_HOME, secrets"]
  DEV["Developers:<br/>Job/Configure in folder A"] -->|"edit, replay"| JOB["Jobs in folder A"]
  JOB -->|"runs on"| AG["Agents (no executors<br/>on controller)"]
  FCRED["Folder A credentials"] -->|"bound into builds"| JOB
  AG -.->|"Agent → Controller<br/>access control"| CTRL
  classDef high fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef mid fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef low fill:#dcfce7,stroke:#15803d,color:#14532d
  class ADM,CTRL high
  class DEV,JOB,FCRED mid
  class AG low
  linkStyle 4 stroke:#dc2626,stroke-dasharray:4
```

## Worked example

Real results from a local test controller (Jenkins 2.580.3 LTS in Docker, configured with JCasC, test-only password).

**Anonymous read depends on one setting.** With `authorizationStrategy: loggedInUsersCanDoAnything` written without options, the resulting `config.xml` had `<denyAnonymousReadAccess>false</denyAnonymousReadAccess>`:

```text
anonymous /api/json -> 200       (returned the instance description and job list)
```

After setting `allowAnonymousRead: false` and starting a fresh container:

```text
anonymous /api/json -> 403
admin /api/json -> 200
```

**CSRF and API tokens.**

```text
admin (password) POST /scriptText without crumb -> 403
crumb field: Jenkins-Crumb
API token created (with crumb and session)
admin (API token) POST /scriptText, no crumb -> runs
```

**What the script console can see.** As admin with an API token, a one-line script listing `$JENKINS_HOME/secrets` returned:

```text
hudson.model.User.DIRNAMES hudson.util.Secret jenkins.model.Jenkins.crumbSalt
jenkins.security.csp.ReportingContext.key master.key
```

Anyone with Overall/Administer, or any build on the built-in node, can read those files. With them and `credentials.xml`, stored credentials can be decrypted.

**A matrix baseline.** A second test controller had the Matrix Authorization Strategy plugin and this JCasC (users `admin` and `dev` in the local realm):

```yaml
jenkins:
  numExecutors: 0
  authorizationStrategy:
    projectMatrix:
      entries:
        - user:  { name: "admin",         permissions: ["Overall/Administer"] }
        - group: { name: "authenticated", permissions: ["Overall/Read"] }
```

Real results:

```text
anon api -> 403
dev api -> 200
dev /script -> 403
admin /script -> 200
<permission>USER:hudson.model.Hudson.Administer:admin</permission>
<permission>GROUP:hudson.model.Hudson.Read:authenticated</permission>
```

In production, use groups from your identity provider instead of local users, and grant Job/Build or Job/Configure through folder-level permissions only where each team needs them.

## What changes if…

**Follow-up:** “Teams need to deploy to production from Jenkins with a real credential. How do you make sure only the reviewed pipeline can use it?”

<details>
<summary>Answer</summary>

1. Put the credential in a dedicated folder whose jobs are created only by an organization or multibranch scan of protected branches. No one gets Job/Configure there, so no hand edits and no Replay.
2. Load the deploy logic from a trusted shared library, configured at folder level and pinned to a protected ref, so the Jenkinsfile can call it but not rewrite it.
3. Add an `input` approval or a separate deploy job that only the release group can trigger.
4. Better still, replace the stored credential with short-lived cloud credentials obtained per build through OIDC, where your cloud and plugins support it, so there's nothing long-lived to steal.

**Common mistake:** relying on log masking. A user who can change the build can print `$(echo $SECRET | base64)` and the mask won't match. Treat every credential a job can bind as readable by everyone who can change that job.

</details>

## Practice and references

**Exercise:** On a local test controller, create a folder-scoped credential and a global one. Create a second folder with a Pipeline job. Which credentials can that job bind? Then give a test user Job/Configure on that folder and check whether the Replay link appears on its builds.

<details>
<summary>Answer key</summary>

The job in the second folder can bind the global credential, because Global scope at the root covers every child context. It can't bind the credential scoped to the first folder. A System-scoped root credential is not available to any job. The test user with Job/Configure sees **Replay**, because Run/Replay is implied by Job/Configure, and can run an edited pipeline that binds the global credential. That's why production credentials shouldn't be global. Run everything locally in Docker; delete the container afterwards.

</details>

**References**

- Official: [Controller isolation](https://www.jenkins.io/doc/book/security/controller-isolation/) — Reading goal: learn why builds must not run on the built-in node and what agent-to-controller access control does.
- Official: [Permissions](https://www.jenkins.io/doc/book/security/access-control/permissions/) — Reading goal: see what Overall/Administer, Job/Configure and Run/Replay allow.
- Official: [CSRF protection](https://www.jenkins.io/doc/book/security/csrf-protection/) — Reading goal: understand crumbs and why API tokens are exempt.
- Official: [In-process script approval](https://www.jenkins.io/doc/book/managing/script-approval/) — Reading goal: understand the Groovy sandbox and the risk of broad approvals.
- Official: [Script console](https://www.jenkins.io/doc/book/managing/script-console/) — Reading goal: see what administrators can run on the controller.
- Official: [Credentials plugin user guide](https://github.com/jenkinsci/credentials-plugin/blob/master/docs/user.adoc) — Reading goal: learn System, Global and folder credential scopes.
- Study: [Using credentials](https://www.jenkins.io/doc/book/using/using-credentials/) — Reading goal: review how credentials are stored and bound.

**Related:** [S-022 Jenkins controller recovery with JCasC](S-022-jenkins-controller-recovery-with-jcasc.md) · [F-024 credentials binding and masking](../01-foundations/F-024-credentials-binding-and-masking.md) · [P-022 Jenkins shared libraries](../02-practitioner/P-022-jenkins-shared-libraries.md)
