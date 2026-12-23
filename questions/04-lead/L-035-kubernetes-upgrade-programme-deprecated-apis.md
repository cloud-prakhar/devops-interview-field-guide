# L-035 · Run a Kubernetes upgrade programme across a fleet without surprises

> “You've inherited about thirty clusters on three different minor versions, and two are already out of patch support. Every upgrade so far has been a fire drill: something breaks because a team's tool or chart still used an old API. Show me concretely how you'd find what will break *before* the next upgrade, and how you'd run upgrades so they become routine.”

**ID:** L-035 · **Band:** Lead · **Technology:** Kubernetes · **Style:** Hands-on · **Roles:** Cloud Platform, SRE, DevOps · **Domains:** Reliability, Architecture · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **Upgrades are a calendar, not a project.** Kubernetes ships about three minor releases a year, and each gets about a year of patch support. A fleet that upgrades once a year will always be catching up.
- **Three evidence sources for deprecated API use**, each answering a different question:
  - client **warnings** (what this request used);
  - the `apiserver_requested_deprecated_apis` **metric** (what this API server has served);
  - **audit events** annotated `k8s.io/deprecated` (*who* called it, and with which user agent).
- **Test against the target version before upgrading.** Run a server-side dry run of every team's rendered manifests against a cluster at the target version. Check add-on CRD versions too, because add-ons deprecate on their own schedule.
- **Separate platform callers from tenant callers.** The cluster's own components may still use a deprecated (but not removed) API. That's noise, not a tenant action.
- **A programme with ownership:**
  - each finding has a named team and a date;
  - waves run from dev through canary production to the rest;
  - exceptions are explicit;
  - the fleet's version spread and out-of-support count are visible to leadership.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd split it into finding the breakage early, and making the upgrade itself boring.

Finding breakage: the API removals are published in advance in the deprecated API migration guide, and beta APIs follow a fixed policy. They stop being served three releases or nine months after deprecation, whichever is longer. So the question is who still calls them. I use three sources:
- **Warnings:** kubectl and client libraries print them on every deprecated call. They're useful to the person running the command, but invisible to the platform team.
- **The metric:** `apiserver_requested_deprecated_apis` tells me which deprecated group, version and resource this API server has served, and in which release each will be removed. It doesn't tell me who.
- **Audit logs:** at Metadata level, every request to a deprecated API carries the annotation `k8s.io/deprecated: "true"`, plus the user and user agent. That's how I turn 'someone calls v1beta1' into 'the deploy ServiceAccount of team X, using a tool at version 0.9'.

I'd run that query across every cluster weekly and file each finding against the owning team with a date.

Second, I'd test before upgrading. Each team's CI renders its manifests, so the platform runs a server-side dry run of them against a staging cluster already at the target version. Anything using a removed version fails there with 'no matches for kind', months before production. I'd also check every add-on's CRDs for versions marked deprecated or no longer served.

Making it boring: a fixed cadence, two upgrades a year minimum, in waves of dev, staging, one canary production cluster, then the rest, with the version skew rules respected at each step. A dashboard shows each cluster's version and how many months of support it has left. The two unsupported clusters go first, with a dated plan. Exceptions need a named owner and an end date.”

</details>

## How it works and why

**The rules that make planning possible.**
- **Release cadence:** Kubernetes releases about three times a year. Releases 1.19 and newer get one year of patch support.
- **Deprecation policy (Rule #4a):**
  - GA API versions can be marked deprecated but must not be removed within a major version.
  - Beta versions are deprecated no more than 9 months or 3 minor releases after introduction, and stop being served 9 months or 3 minor releases after deprecation, whichever is longer in each case.
  - Alpha versions can be removed in any release.
- **What the rules mean in practice:**
  - A beta API you depend on has a known end date.
  - A deprecated GA API, such as core `v1` Endpoints (deprecated in 1.33 in favour of `discovery.k8s.io/v1` EndpointSlice), shows an empty `removed_release`: it's a migration to plan, not a deadline.
- **The migration guide** lists removals by release (for example `flowcontrol.apiserver.k8s.io/v1beta3` in 1.32 and `policy/v1beta1` PodDisruptionBudget in 1.25). It recommends three steps: test with the deprecated APIs disabled (`--runtime-config=<group>/<version>=false`), locate use with warnings, metrics and audit, then migrate.

**What each evidence source can and can't tell you.**

| Source | Tells you | Doesn't tell you |
| --- | --- | --- |
| Warning header (`299 - "…"`), printed by kubectl | That *this* request used a deprecated API | Anything, unless a human reads it |
| `apiserver_requested_deprecated_apis` | Group, version, resource, and `removed_release` served by this API server process | Who called it; it's per API server process, so check every replica |
| Audit event with `k8s.io/deprecated: "true"` | User, user agent, verb, URI, time | Nothing about callers that haven't run yet (monthly jobs) |
| Server-side dry run on the target version | Manifests that will fail after the upgrade | Clients that build requests in code |

No single source is enough. Code-built requests only show up in audit logs and only when they run, so the weekly query needs a long enough window to catch monthly jobs. That's also why the dry run is needed alongside it.

**Server-side dry run** (`kubectl apply --dry-run=server`, or `?dryRun=All` on the API) runs admission and validation as normal but persists nothing. Against a cluster at the target version, a removed API version fails at the mapping step, before anything is sent.

The diagram is the programme loop for each release.

```mermaid
flowchart LR
  R["new minor release<br/>(about 3 a year)"] -->|"read migration guide<br/>and add-on notes"| I["inventory: cluster versions,<br/>add-ons, CRD versions"]
  I -->|"weekly fleet query"| D["detect: metric + audit<br/>k8s.io/deprecated by user agent"]
  I -->|"render team manifests"| T["server dry run on a cluster<br/>at the target version"]
  D -->|"finding with owner + date"| F["teams migrate"]
  T -->|"no matches for kind"| F
  F -->|"zero tenant findings"| W["upgrade waves:<br/>dev, staging, canary prod, rest"]
  W -->|"next release"| R
  W -.->|"blocker found"| X["pause wave,<br/>exception with end date"]
  X -.-> F
  classDef step fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef gate fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class R,I,D,T step
  class F gate
  class W good
  class X bad
```

## Worked example

**Lab** (real runs, 2026-12-23, single-node k3s v1.37.4). I turned on audit logging at Metadata level through k3s's config file (`kube-apiserver-arg: audit-policy-file=…, audit-log-path=…`), then created a ServiceAccount `legacy-ci` with the `view` role to play an old deploy tool.

**1. The warning a human sees.**

```text
$ kubectl get endpoints -n default
Warning: v1 Endpoints is deprecated in v1.33+; use discovery.k8s.io/v1 EndpointSlice
NAME         ENDPOINTS         AGE
kubernetes   172.17.0.2:6443   15h
```

The same call from the "old tool" (`curl` with user agent `legacy-deployer/0.9`) got HTTP 200 and a response header the tool silently ignored:

```text
warning: 299 - "v1 Endpoints is deprecated in v1.33+; use discovery.k8s.io/v1 EndpointSlice"
```

The same client calling `discovery.k8s.io/v1` EndpointSlices got no warning.

**2. The metric.** The empty `removed_release` matches the GA rule: deprecated, not scheduled for removal.

```text
apiserver_requested_deprecated_apis{group="",removed_release="",resource="endpoints",subresource="",version="v1"} 1
```

**3. The audit log names the callers.** A short script groups events annotated `k8s.io/deprecated` by user, user agent and API:

```python
for line in open(path):
    e = json.loads(line)
    if e.get("annotations", {}).get("k8s.io/deprecated") != "true":
        continue
    o = e.get("objectRef", {})
    api = f'{o.get("apiGroup") or "core"}/{o.get("apiVersion")} {o.get("resource")}'
    counts[(e["user"]["username"], e.get("userAgent", "").split(" ")[0], api, e["verb"])] += 1
```

```text
count  user                                                     user agent            api                verb
    9  system:serviceaccount:kube-system:endpoint-controller    k3s/v1.37.4+k3s1      core/v1 endpoints  update
    6  system:apiserver                                         k3s/v1.37.4+k3s1      core/v1 endpoints  get
    3  system:serviceaccount:default:legacy-ci                  legacy-deployer/0.9   core/v1 endpoints  list
    1  system:admin                                             kubectl/v1.37.4+k3s1  core/v1 endpoints  list
```

The top two rows are the cluster's own components, still maintaining the deprecated Endpoints API for compatibility. They're platform noise to filter out, not a tenant action. The third row is the finding: a ServiceAccount and a tool version you can file against a team.

**4. Dry-run old manifests against the target version.** Three manifests, two using APIs removed in earlier releases:

```text
$ kubectl apply --dry-run=server -f manifests/
configmap/ok created (server dry run)
resource mapping not found for name: "ci" namespace: "" from "manifests/fs.yaml": no matches for kind "FlowSchema" in version "flowcontrol.apiserver.k8s.io/v1beta3"
ensure CRDs are installed first
resource mapping not found for name: "web" namespace: "default" from "manifests/pdb.yaml": no matches for kind "PodDisruptionBudget" in version "policy/v1beta1"
ensure CRDs are installed first
exit=1
```

The non-zero exit code is what makes this a CI gate.

**5. Add-on CRDs deprecate on their own schedule.** The Gateway API CRDs bundled in this cluster already mark old versions:

```text
tcproutes.gateway.networking.k8s.io  v1alpha2  served=False  deprecated=True  "The v1alpha2 version of TCPRoute has been deprecated … Please upgrade to v1."
tlsroutes.gateway.networking.k8s.io  v1alpha3  served=False  deprecated=True
```

The query reads `.spec.versions[].deprecated` and `.served` from every CRD.

**An illustrative fleet dashboard** (fictional clusters and dates):

| Cluster group | Version | Months of patch support left | Tenant deprecated-API findings | Wave |
| --- | --- | --- | --- | --- |
| legacy-eu (2) | 1.35 | 0 (out of support) | 4 (2 teams, due in 3 weeks) | First, with exception owner |
| dev (6) | 1.37 | 7 | 0 | 1 |
| staging (4) | 1.37 | 7 | 1 | 2 |
| prod canary (1) | 1.36 | 3 | 0 | 3 |
| prod (17) | 1.36 | 3 | 3 | 4 |

## What changes if…

**Follow-up:** “A product team says they can't migrate their deprecated API calls before the deadline because the tool's vendor hasn't released a fix. Do you hold the whole fleet's upgrade for them?”

<details>
<summary>Answer</summary>

Not the whole fleet. I'd contain the exception:
- **Check the real deadline.** If the API is GA and deprecated, like v1 Endpoints, nothing breaks at the next upgrade, so it's a tracked migration, not a blocker. If it's a beta version being removed in the target release, it *will* break.
- **Isolate the dependency.** Upgrade every cluster that doesn't run the tool. Hold only the clusters that do, with a written exception: an owner, the risk (patch support ending), an end date, and a review date.
- **Look for a workaround.** That might be an older or newer version of the tool, a fork, a wrapper that renders to the new API, or replacing the tool.
- **Escalate with facts.** Raise the vendor issue at the right level, and make the business trade-off visible: running a cluster out of patch support means no security fixes.

**Common mistake:** relying on a static manifest scan alone. Scanning Git catches YAML, but it misses clients that build requests in code, such as operators, CI tools and scripts. Those only show up in audit events with `k8s.io/deprecated`, and only when they run, so the audit window must be long enough to catch monthly jobs.

</details>

## Practice and references

**Exercise:** On a local cluster (kind, minikube or k3s), turn on audit logging at Metadata level. Make one call to a deprecated API as yourself and one from a ServiceAccount with a custom user agent. Then write a query that lists deprecated callers by user and user agent, excluding the cluster's own components. Which audit fields do you use, and how do you exclude the platform's own calls?

<details>
<summary>Answer key</summary>

- **Select** events whose `annotations["k8s.io/deprecated"]` is `"true"`.
- **Group by** `user.username`, the first token of `userAgent`, `objectRef.apiGroup`/`objectRef.apiVersion`/`objectRef.resource`, and `verb`. To sort by urgency, join the result on group, version and resource with the `removed_release` label of `apiserver_requested_deprecated_apis`.
- **Exclude platform callers** by username: `system:apiserver`, `system:kube-controller-manager`, and ServiceAccounts in `kube-system` such as `endpoint-controller`. Keep that list in one place, reviewed each release, so a real tenant in `kube-system` isn't hidden for ever.
- **Expected output** in the lab above: after exclusion, only `system:serviceaccount:default:legacy-ci` with `legacy-deployer/0.9` remains, plus your own kubectl call.
- On kind, pass the audit flags through the cluster config's `kubeadmConfigPatches`. On k3s, use `kube-apiserver-arg` in `/etc/rancher/k3s/config.yaml` and restart. Remove the flags and the log afterwards.

</details>

**References**

- Official: [Deprecated API migration guide](https://kubernetes.io/docs/reference/using-api/deprecation-guide/) — Reading goal: list removals by release and read the "What to do" section.
- Official: [Kubernetes deprecation policy](https://kubernetes.io/docs/reference/deprecation-policy/) — Reading goal: learn Rule #4a for GA, beta and alpha lifetimes.
- Official: [Kubernetes release cycle](https://kubernetes.io/releases/release/) — Reading goal: confirm the release cadence and the length of patch support.
- Official: [Kubernetes API concepts: dry run](https://kubernetes.io/docs/reference/using-api/api-concepts/) — Reading goal: understand what a server-side dry run checks and what it never persists.
- Official: [Auditing](https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/) — Reading goal: choose audit levels and write a policy file.
- Study: [Warning: Helpful Warnings Ahead (Kubernetes blog)](https://kubernetes.io/blog/2020/09/03/warnings/) — Reading goal: see how warnings, the deprecated-API metric and the audit annotation fit together.

**Related:** [S-035 in-place versus blue/green cluster upgrade](../03-senior/S-035-kubernetes-in-place-versus-blue-green-cluster-upgrade.md) · [L-036 API server overload from a controller](L-036-kubernetes-api-server-overload-from-controller.md)
