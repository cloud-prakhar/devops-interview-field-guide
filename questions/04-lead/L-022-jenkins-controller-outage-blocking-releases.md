# L-022 · Lead the response when the Jenkins controller outage blocks releases

> “Monday morning the shared Jenkins controller starts returning errors, then won't come back after a restart. Forty teams can't build or deploy, and a security fix must ship today. You're the incident lead. Walk me through the first two hours and what changes afterwards.”

**ID:** L-022 · **Band:** Lead · **Technology:** Jenkins · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Verified:** 2026-12-22

[← Lead index](README.md)

## What I’m listening for

- **Incident structure first.** You act as incident commander, put a technical lead on the fix and someone on communications. Updates go out on a fixed cadence, and you declare a release freeze with an exception path.
- **Two tracks in parallel:** fix in place, and restore elsewhere. A timebox decides between them.
- **Safe, evidence-based fixes:**
  - check disk, memory and the startup log;
  - free space without deleting what you can't get back;
  - disable a broken plugin with a `.jpi.disabled` file instead of guessing.
- **An emergency release path** for the security fix that keeps controls: review, approval and audit. It is not “someone deploys from a laptop”.
- **Follow-up that reduces blast radius:**
  - build discarders and disk alerts;
  - plugins pinned and tested before rollout;
  - restore drills;
  - splitting the single controller, or moving off it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First five minutes: declare an incident, take incident command, and name a technical lead, who's not me, plus a comms person. We post a status update every 30 minutes and freeze releases, with an exception path for the security fix.

Diagnosis, from the controller host:
- `df -h` on `JENKINS_HOME`;
- memory and the Java process;
- the startup log.

Say we find two things. The disk is at 100%, because hundreds of jobs have no build discarder and artifacts piled up. And the restart applied plugin updates someone queued on Friday; one of them now fails to load.

Fix in place, timeboxed to 45 minutes:
1. Free space safely: move old build artifacts to another volume rather than delete them, and clear workspaces, which Jenkins doesn't need backed up.
2. Disable the failing plugin with a `PLUGIN.jpi.disabled` file, or restore its previous version from backup.
3. Start Jenkins and confirm that jobs load and agents connect.

In parallel, someone starts a restore of last night's backup on a new host, using our configuration-as-code setup. If the in-place fix misses the timebox, we cut over.

For the security fix: if Jenkins isn't back within the time the risk allows, we use the documented break-glass path. The change is reviewed and approved as normal, then deployed by a pre-built, audited pipeline in our fallback system, such as a GitHub Actions workflow with environment approval. It is not run by hand.

Afterwards there's a blameless review. Actions: build discarders as a default, a disk alert on `JENKINS_HOME`, plugin changes through a staging controller, a quarterly restore drill. Longer term, split by team or migrate, so one controller can't stop the whole company.”

</details>

## How it works and why

**Why one controller stops everyone.** The Jenkins controller holds the job configuration, build history and the queue. It also schedules every build. Agents do the work but can't start anything without it. One controller for forty teams is a single point of failure for delivery.

**Common causes of a controller that won't come back.**

| Cause | Signal | Safe action |
| --- | --- | --- |
| `JENKINS_HOME` full | `No space left on device` in logs, HTTP 500s on save | Move old artifacts or builds to another volume; clear `workspace/` |
| Plugin update applied on restart | Startup errors naming a plugin; failed dependency | `touch $JENKINS_HOME/plugins/NAME.jpi.disabled` or restore previous `.jpi` |
| Heap exhausted | `OutOfMemoryError` in log; long garbage collection pauses | Raise heap within host memory; capture a heap dump for later |
| Corrupt config after a full disk | XML parse errors for a job or the main config | Restore that file from backup |

**Disabling a plugin without the UI.** The Jenkins docs describe creating `JENKINS_HOME/plugins/PLUGIN_NAME.jpi.disabled` on the controller. Configuration created by that plugin then behaves as if the plugin were uninstalled: it gives warnings on boot but is otherwise ignored. That gets a controller up even when the broken plugin prevents the UI from loading.

**What to back up and what not.** Jenkins backup guidance:
- **back up** `JENKINS_HOME`, including the controller key in `secrets/`, without which stored credentials can't be decrypted;
- **usually skip** `workspace/`, which can be rebuilt from source control.

That also tells you what is safe to clear in a disk emergency.

**Two tracks and a timebox.** Fixing in place is usually faster but can surprise you. Restoring elsewhere is slower but predictable if you've rehearsed it ([S-022](../03-senior/S-022-jenkins-controller-recovery-with-jcasc.md)). Running both and choosing by a pre-agreed timebox avoids sinking hours into one path.

```mermaid
flowchart TD
  D["Incident declared<br/>IC, tech lead, comms"] -->|"track A"| F["Fix in place:<br/>disk, plugin, heap"]
  D -->|"track B"| R["Restore backup<br/>on new host"]
  F -->|"healthy before timebox"| OK["Resume builds<br/>lift freeze in stages"]
  F -->|"timebox missed"| C["Cut over to restored controller"]
  R -->|"ready"| C
  C -->|"verify jobs, agents, credentials"| OK
  D -->|"security fix can't wait"| BG["Break-glass release:<br/>reviewed, approved, audited pipeline"]
  classDef cmd fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef work fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class D cmd
  class F,R,C work
  class OK good
  class BG warn
```

The diagram shows the incident lead (purple) running both tracks (blue) toward one healthy state (green). The break-glass release (amber) is a separate, controlled path for the one change that can't wait.

**Break-glass releases.** An emergency path that skips review is how an outage becomes a security incident. The path must exist before the outage: a documented pipeline in another system, using the same artifact signing and environment approvals, tested twice a year.

## Worked example

**Reproducing two failure modes locally** (real runs; Jenkins 2.580.3 in Docker with the setup wizard disabled for the lab, which leaves it unsecured and bound to `127.0.0.1` only).

*A full `JENKINS_HOME`.* The home was a 200 MB tmpfs, filled with a large file:

```text
$ df -h /var/jenkins_home
tmpfs           200M  200M     0 100% /var/jenkins_home
$ curl ... --data-binary @job.xml "$J/createItem?name=release-app"
createItem HTTP 500
# controller log:
javax.xml.transform.TransformerException: org.xml.sax.SAXException: java.io.IOException: No space left on device
$ rm /var/jenkins_home/fill          # free the space
$ curl ... --data-binary @job.xml "$J/createItem?name=release-app"
createItem HTTP 200
```

Saves fail with HTTP 500 while the disk is full. A failed save during a real incident is how job configs get lost, so check recent config changes once space is back.

*Disabling a plugin by file.*

```text
$ curl -s "$J/pluginManager/api/json?depth=1&tree=plugins[shortName,active,enabled]"   # before
{'active': True, 'enabled': True, 'shortName': 'timestamper', ...}
$ touch /var/jenkins_home/plugins/timestamper.jpi.disabled && restart
# controller log:
INFO hudson.ClassicPluginStrategy#createPluginWrapper: Plugin timestamper.jpi is disabled
{'active': False, 'enabled': False, 'shortName': 'timestamper', ...}
```

Containers and images were removed afterwards.

**An illustrative incident timeline.**

| Time | Event |
| --- | --- |
| 09:10 | Errors reported; incident declared; release freeze announced |
| 09:20 | Disk 100% on `JENKINS_HOME`; restore from backup started on a new host (track B) |
| 09:40 | 180 GB of artifacts moved to a spare volume; restart fails on a plugin queued for update |
| 09:50 | Plugin disabled by file; controller starts; jobs load, agents reconnect |
| 10:05 | Security fix pipeline runs normally; freeze lifted for teams in waves |
| 10:30 | Track B stopped; review scheduled |

**Follow-up actions with owners** (illustrative):
- Organisation-wide default `buildDiscarder` through a shared library or folder property.
- Alert at 80% `JENKINS_HOME` use, with a forecast of when it fills.
- Plugins pinned in a versioned list, installed with the plugin installation manager tool, and tested on a staging controller first.
- Quarterly restore drill with a measured time.
- A decision paper on splitting or migrating ([L-023](L-023-decommission-jenkins-migration-sequencing.md)).

## What changes if…

**Follow-up:** “A product director asks you to let their team deploy the security fix by hand from an engineer's laptop, ‘just this once’. What do you say?”

<details>
<summary>Answer</summary>

No to the laptop, and yes to a controlled fast path.

A manual deploy skips the controls that make the release trustworthy:
- the build from reviewed source;
- artifact provenance;
- approvals;
- the audit trail.

That is exactly the kind of change that later turns out to be the problem.

I'd offer three choices, with times:
1. Wait for Jenkins: we expect it back within the timebox, and I'll update on the cadence.
2. Use the documented break-glass pipeline, with the same review and approval.
3. If neither works and the risk is critical, apply a mitigation that doesn't need a deploy, such as a feature flag, a web application firewall rule or a config change through the normal tool.

I'd also record the request and the decision in the incident log.

**Common mistake:** having no break-glass path at all, so the pressure in the moment produces an unsafe one. Design and rehearse the emergency route before you need it.

</details>

## Practice and references

**Exercise:** In a local Jenkins container with one extra plugin, disable that plugin by creating `PLUGIN.jpi.disabled`, restart, and confirm through the plugin manager API that it is inactive. Then write the runbook step for “controller fails to start after a plugin update”.

<details>
<summary>Answer key</summary>

After the restart, the plugin manager API shows `active: false, enabled: false`, and the log says `Plugin NAME.jpi is disabled`.

The runbook step should say:
1. Read the startup log for the failing plugin and any dependency errors.
2. Create the `.disabled` file for that plugin. Also disable plugins that depend on it, or restore the previous `.jpi` from backup.
3. Restart and check jobs, agents and credentials.
4. Record which jobs use features of the disabled plugin, because their steps will fail until it is fixed.
5. Open a follow-up to test the plugin update on staging.

Run it locally and bind only to `127.0.0.1`; remove containers and images afterwards.

</details>

**References**

- Official: [Managing plugins](https://www.jenkins.io/doc/book/managing/plugins/) — Reading goal: learn how to disable a plugin by file and how plugins are stored.
- Official: [Backing up and restoring Jenkins](https://www.jenkins.io/doc/book/system-administration/backing-up/) — Reading goal: know what to back up, the controller key, and what can be skipped.
- Official: [Pipeline syntax: options](https://www.jenkins.io/doc/book/pipeline/syntax/) — Reading goal: use `buildDiscarder` to limit stored builds.
- Official: [Jenkins system properties](https://www.jenkins.io/doc/book/managing/system-properties/) — Reading goal: see what `jenkins.install.runSetupWizard=false` does and why it is lab-only.
- Official: [Plugin installation manager tool](https://github.com/jenkinsci/plugin-installation-manager-tool) — Reading goal: pin plugin versions in a file installed at image build.
- Study: [Managing incidents (Google SRE book)](https://sre.google/sre-book/managing-incidents/) — Reading goal: learn the incident commander, operations and communications roles.

**Related:** [S-022 Jenkins controller recovery with JCasC](../03-senior/S-022-jenkins-controller-recovery-with-jcasc.md) · [P-024 Jenkins agent disk full](../02-practitioner/P-024-jenkins-agent-disk-full-and-workspace-collisions.md) · [L-023 decommission Jenkins](L-023-decommission-jenkins-migration-sequencing.md)
