# L-037 · Design the golden path for a new service on the internal Kubernetes platform

> “Teams take about six weeks to get a new service into production on our Kubernetes platform: tickets for a namespace, a pipeline, DNS, secrets, dashboards and a security review. Some teams give up and run things on VMs. Design a golden path that gets a new service from ‘idea’ to production in a day, safely. What does a team actually do, what does the platform do for them, and how do you keep the guardrails without bringing back the tickets?”

**ID:** L-037 · **Band:** Lead · **Technology:** Kubernetes · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Architecture, Security, Reliability · **Verified:** 2026-12-23

[← Lead index](README.md)

## What I’m listening for

- **A product, not a project.** The golden path is the recommended, supported route: a template, docs and automation. It isn't the only route allowed. Teams choose it because it's easier.
- **Trace the whole path:**
  - template → repository → CI → image → GitOps → namespace with guardrails → observability and ownership by default;
  - plus the failure and recovery path: what happens when a deploy goes wrong.
- **Guardrails in the platform, not in reviews:**
  - admission policy (Pod Security, ValidatingAdmissionPolicy), quotas, network policy defaults;
  - rolled out in warn and audit mode before they deny.
- **Thinnest viable platform.** Build on managed services and existing open-source tools. Spend platform effort on what's specific to the business.
- **Measure it:**
  - lead time for a new service;
  - golden path adoption;
  - policy violations in audit mode;
  - the teams who leave the path, and why.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd design the path from the developer's side first. A developer picks a service template in the portal, gives a name and a team, and gets a repository, a pipeline and a running dev deployment within the hour.

Behind that one action, the platform does six things:
1. **Creates the repository from the template:** app skeleton, Dockerfile, a Kubernetes manifest or Helm values with sensible defaults (requests, probes, PodDisruptionBudget), and a reusable CI workflow reference rather than a copied pipeline.
2. **Provisions the namespace** per environment through the same GitOps repo the platform uses: namespace labels for the team and cost centre, RBAC bound to the team's group, a ResourceQuota and LimitRange, Pod Security `restricted`, and a default-deny NetworkPolicy with the standard allowances.
3. **CI** builds, tests, scans and pushes an image, then opens a change to the environment's GitOps repo. It never runs `kubectl` against production with long-lived credentials.
4. **GitOps** syncs to the cluster, so the desired state is reviewed, versioned and easy to roll back by reverting a commit.
5. **Observability is on by default:** standard labels mean metrics, logs and alerts route to the team's on-call, and an SLO template exists from day one.
6. **DNS and certificates** come from controllers watching Ingress or Gateway objects, not from tickets.

The guardrails sit in the cluster, not in a review meeting. Pod Security admission and ValidatingAdmissionPolicies check things like owner labels, resource requests and probes. I'd roll every new policy out as warn and audit first, use the audit log to find and help violators, and only then switch to deny. Otherwise the first time an existing team changes anything, they're blocked.

Failure path: a bad deploy fails its readiness probe, so the rollout stalls rather than taking traffic. The team reverts the GitOps commit. Alerts route to the team, not the platform.

To keep it a product: measure lead time to first production deploy, adoption, and why teams leave the path. Keep an escape hatch with fewer guarantees for teams with real needs, and make sure the path stays the easier route.”

</details>

## How it works and why

**Why a golden path and not mandates.** The CNCF Platforms white paper describes a golden path as an initial project template and documentation for a workflow such as building, scanning, testing, deploying and observing a web application on Kubernetes. It says platforms should be self-service: users request and receive capabilities autonomously and automatically. It also advises building the thinnest viable platform layer over managed providers. A path that is mandatory but harder than the alternative produces shadow platforms, which is exactly the VM drift in the question.

**The request path for "new service" and for "deploy".** The diagram shows both, and where each guardrail acts.

```mermaid
flowchart LR
  DEV["developer"] -->|"1 pick template,<br/>name, team"| PORTAL["portal / CLI<br/>(scaffolder)"]
  PORTAL -->|"2 create repo<br/>from template"| REPO["service repo:<br/>app, Dockerfile, manifests,<br/>reusable CI reference"]
  PORTAL -->|"3 PR: namespace,<br/>RBAC, quota, netpol"| PGIT["platform GitOps repo"]
  REPO -->|"4 push: build, test,<br/>scan, push image"| CI["CI"]
  CI -->|"5 PR: new image tag"| EGIT["environment<br/>GitOps repo"]
  PGIT -->|"sync"| GO["GitOps controller"]
  EGIT -->|"sync"| GO
  GO -->|"6 apply"| ADM{"admission:<br/>Pod Security,<br/>ValidatingAdmissionPolicy,<br/>quota"}
  ADM -->|"allowed"| NS["team namespace:<br/>Deployment, PDB,<br/>Service, route"]
  ADM -.->|"denied: clear message<br/>back to the PR"| EGIT
  NS -->|"labels route signals"| OBS["metrics, logs, alerts,<br/>SLO to team on-call"]
  NS -.->|"probe fails: rollout stalls,<br/>revert commit"| EGIT
  classDef dev fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef plat fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef guard fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef run fill:#dcfce7,stroke:#15803d,color:#14532d
  class DEV,REPO,CI dev
  class PORTAL,PGIT,EGIT,GO plat
  class ADM guard
  class NS,OBS run
```

**Guardrails as code, not as reviews.**
- **Pod Security admission** enforces the `restricted` profile per namespace, through labels (see S-039).
- **ValidatingAdmissionPolicy** (stable since Kubernetes v1.30) runs Common Expression Language (CEL) rules inside the API server, with no webhook to operate. Each binding chooses `validationActions`:
  - `Deny` rejects the request;
  - `Warn` returns a warning to the client;
  - `Audit` records the failure in the audit event.
  `Deny` and `Warn` can't be combined. A `namespaceSelector` scopes the binding to tenant namespaces.
- **ResourceQuota, LimitRange and default-deny NetworkPolicy** are created with the namespace, so a new team can't exhaust the cluster or reach everything by default.

**Why warn-then-deny matters.** A policy in `Deny` mode applies to every CREATE and UPDATE of matching objects, including objects that existed before the policy. The lab shows an existing non-compliant Deployment that can no longer be changed once the policy denies. Run `Warn` + `Audit` first, use the audit annotations to list violators, fix them with their owners, then switch to `Deny`.

**Failure and recovery path.** A broken release fails readiness, so the Deployment's rollout stalls with the old Pods still serving (see F-035 and P-034). Recovery is a revert in the environment repo, which the GitOps controller applies. Alerts follow the `team` label to the owning team.

## Worked example

**Lab: rolling out a golden-path policy** (real run, 2026-12-23, k3s v1.37.4). The policy requires every Deployment in namespaces labelled `platform.example.com/tenant=true` to have a `team` label, CPU and memory requests, and a readiness probe:

```yaml
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicy
metadata: {name: golden-path-deployments}
spec:
  failurePolicy: Fail
  matchConstraints:
    resourceRules:
    - {apiGroups: ["apps"], apiVersions: ["v1"], operations: ["CREATE", "UPDATE"], resources: ["deployments"]}
  validations:
  - expression: "has(object.metadata.labels) && 'team' in object.metadata.labels"
    message: "golden path: add a 'team' label so cost and alerts route to an owner"
  - expression: "object.spec.template.spec.containers.all(c, has(c.resources) && has(c.resources.requests) && 'cpu' in c.resources.requests && 'memory' in c.resources.requests)"
    message: "golden path: every container needs CPU and memory requests"
  - expression: "object.spec.template.spec.containers.all(c, has(c.readinessProbe))"
    messageExpression: "'golden path: add a readinessProbe to ' + object.spec.template.spec.containers.filter(c, !has(c.readinessProbe)).map(c, c.name).join(', ')"
---
apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicyBinding
metadata: {name: golden-path-deployments}
spec:
  policyName: golden-path-deployments
  validationActions: [Warn, Audit]
  matchResources:
    namespaceSelector:
      matchLabels: {platform.example.com/tenant: "true"}
```

**Phase 1: Warn and Audit.** A bare `kubectl create deployment` is accepted with three warnings:

```text
deployment.apps/bare created
Warning: Validation failed for ValidatingAdmissionPolicy 'golden-path-deployments' with binding 'golden-path-deployments': golden path: add a 'team' label so cost and alerts route to an owner
Warning: Validation failed for ValidatingAdmissionPolicy 'golden-path-deployments' with binding 'golden-path-deployments': golden path: every container needs CPU and memory requests
Warning: Validation failed for ValidatingAdmissionPolicy 'golden-path-deployments' with binding 'golden-path-deployments': golden path: add a readinessProbe to nginx-unprivileged
```

The audit event carries `validation.policy.admission.k8s.io/validation_failure` with all three messages. That's the list of violators to work through with their owners.

**Phase 2: Deny.**

```text
create bare2          -> forbidden: ... denied request: golden path: add a 'team' label so cost and alerts route to an owner
create web (compliant) -> deployment.apps/web created
set env on old 'bare' -> forbidden: ... denied request: golden path: add a 'team' label ...
scale old 'bare'      -> deployment.apps/bare scaled
```

Three lessons from the run:
- **Deny shows only the first failure.** In this run only the `team` message came back, so a developer fixes one rule, retries and hits the next. The Warn phase showed all three at once. Put the full checklist in the template, so nobody discovers rules one at a time.
- **Existing objects are caught on their next change.** The old `bare` Deployment couldn't even have an environment variable changed. That's why the audit phase and owner outreach come first.
- **Subresources aren't matched unless you list them.** `kubectl scale` goes through `deployments/scale`, which this policy's `resources: ["deployments"]` doesn't cover. Decide deliberately which subresources a policy should see.

**Illustrative outcome metrics** (fictional, for a quarterly platform review):

| Measure | Before | After two quarters |
| --- | --- | --- |
| Lead time, new service to first production deploy | 6 weeks (median) | 1 day (median) |
| New services on the golden path | n/a | 23 of 26 |
| Tickets to the platform team per new service | 7 | 0 (namespace PR auto-approved by policy) |
| Policy violations found in audit mode before deny | n/a | 41, all fixed before switching |
| Teams that left the path | n/a | 3: GPU workloads (a template is now planned) |

## What changes if…

**Follow-up:** “A senior engineer says the golden path is too restrictive: their team needs a sidecar the template doesn't support and wants cluster-admin to install it themselves. How do you handle it?”

<details>
<summary>Answer</summary>

Treat it as product feedback, not a policy exception:
- **Find the need behind the request.** Is the sidecar for a service mesh, a log shipper or a secrets agent? If one team needs it, others probably will.
- **Offer a supported extension point.** That might be a documented way to add a sidecar to the template's values, or a platform-owned add-on any team can enable. Then it's covered by upgrades and policies.
- **No cluster-admin.** Cluster-scoped installs affect every tenant (see L-034). If they truly need control of cluster-scoped objects, the answer is a dedicated cluster or virtual control plane with fewer platform guarantees, chosen knowingly.
- **Close the loop.** Publish the decision and, if it becomes a supported option, add it to the template so the next team doesn't ask.

**Common mistake:** measuring the platform by features shipped. If teams still go around it, more features won't help. Lead time, adoption, and the reasons teams leave the path are the measures that matter.

</details>

## Practice and references

**Exercise:** Write a ValidatingAdmissionPolicy that requires every Deployment in tenant namespaces to set `spec.replicas` of at least 2 when the namespace is labelled `env=prod`. Roll it out as you would in production. Which `validationActions` do you start with, how do you find existing violators, and what do you check before switching to deny?

<details>
<summary>Answer key</summary>

- **Policy:** match `apps/v1` `deployments` on CREATE and UPDATE, with an expression such as `object.spec.replicas >= 2` and a clear message. Scope it with a binding whose `namespaceSelector` matches `env: prod` (plus your tenant label).
- **Start with `validationActions: [Warn, Audit]`.** Developers see warnings, and the audit log records `validation.policy.admission.k8s.io/validation_failure` annotations.
- **Find violators** by querying the audit log for that annotation and the policy name, or by listing Deployments with fewer than 2 replicas in the matching namespaces. Fix them with their owners, or record exceptions with dates.
- **Before switching to `[Deny]`**, check:
  - that the violator list is empty or every remaining item has an exception;
  - that HorizontalPodAutoscaler-managed Deployments are compatible;
  - whether `deployments/scale` should be matched too. In the lab, `kubectl scale` bypassed a policy that matched only `deployments`.
- Test it on a local cluster first and delete the policy and binding afterwards.

</details>

**References**

- Official: [Validating Admission Policy](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/) — Reading goal: learn policies, bindings, `validationActions` and `messageExpression`.
- Official: [Pod Security Admission](https://kubernetes.io/docs/concepts/security/pod-security-admission/) — Reading goal: apply enforce, audit and warn modes per namespace.
- Official: [Multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/) — Reading goal: choose the namespace-level controls the golden path sets up.
- Study: [CNCF Platforms white paper](https://tag-app-delivery.cncf.io/whitepapers/platforms/) — Reading goal: read the attributes of a platform, including golden paths, self-service and the thinnest viable platform.

**Related:** [L-029 self-service platform versus ticket queue](L-029-self-service-platform-versus-ticket-queue.md) · [S-039 multi-tenant namespace security](../03-senior/S-039-kubernetes-multi-tenant-namespace-security.md) · [L-034 one cluster or many](L-034-kubernetes-one-cluster-versus-many.md) · [F-035 failing readiness probe](../01-foundations/F-035-kubernetes-failing-readiness-probe.md)
