# P-037 · Designing NetworkPolicies for a namespace

> “Right now any Pod in our cluster can reach our database Pods. Design NetworkPolicies so only our API can reach the database, while the web front end stays reachable. What would you roll out, and in what order?”

**ID:** P-037 · **Band:** Practitioner · **Technology:** Kubernetes · **Style:** Architecture · **Roles:** Cloud Platform, DevOps, SRE · **Domains:** Security, Networking, Architecture · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **By default every Pod accepts all traffic.** A Pod becomes isolated for a direction only when a policy selects it for that direction.
- **Policies are additive allow-lists.** There's no "deny" rule: the allowed traffic is the union of every policy that applies.
- **Both ends must allow a connection:** egress at the source and ingress at the destination, once each side is isolated.
- **Default-deny egress breaks DNS** unless you allow port 53 to the cluster DNS.
- **It only works if the network plugin enforces it.** Without that, the objects are accepted and have no effect.
- **A safe rollout order:** allow rules first, then default deny, testing at each step.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, I'd check our network plugin enforces NetworkPolicy. If it doesn't, the API accepts the objects and nothing changes.

The model is allow-lists. A Pod is open until some policy selects it for ingress or egress, and then only what some policy allows gets through. Policies never conflict; they add up.

For this namespace I'd write a policy that lets the web Pods accept traffic on their port from the ingress controller's namespace, and one that lets the database accept port 5432 only from Pods labelled `app: api`. Then a default-deny ingress policy for the whole namespace, `podSelector: {}` with `policyTypes: [Ingress]`, so everything else is closed.

Egress is the second phase. A default-deny egress policy stops data from leaving, but it also blocks DNS, so I'd always pair it with a rule allowing UDP and TCP 53 to the `kube-dns` Pods in `kube-system`. Then the API needs an egress rule to the database.

Order matters to avoid an outage: deploy the allow rules first, then the deny, and test each path from a real Pod after each step, ideally in staging first.”

</details>

## How it works and why

**Isolation.** From the docs: by default a Pod is non-isolated for ingress, so all inbound connections are allowed. It becomes isolated for ingress if any NetworkPolicy selects it and has `Ingress` in its `policyTypes`. The same applies to egress. Reply traffic for allowed connections is allowed automatically.

**Additive.** Policies don't conflict. For a given Pod and direction, the allowed connections are the union of what all applicable policies allow.

**Both ends.** For a connection from Pod A to Pod B to be allowed, the egress policy on A and the ingress policy on B must both allow it. A side that isn't isolated allows everything.

**Selectors.**
- `podSelector` in `from`/`to`: Pods in the policy's own namespace.
- `namespaceSelector`: all Pods in matching namespaces. Every namespace has the immutable label `kubernetes.io/metadata.name: <name>`, so you can target one by name.
- Both in **one** list element means AND: those Pods in those namespaces. As two separate elements they mean OR, which is a common source of over-broad rules.

**Enforcement.** The cluster must use a network plugin that supports NetworkPolicy. Creating a policy without a controller that implements it has no effect. The k3s cluster below uses k3s's embedded controller, built on kube-router's library.

The diagram shows the target state: arrows are allowed paths, and anything not drawn is blocked.

```mermaid
flowchart LR
  IC["Ingress controller<br/>other namespace"] -->|"TCP 8080 allowed"| W["web Pods<br/>app=web"]
  A["api Pods<br/>app=api"] -->|"TCP 5432 allowed<br/>egress + ingress"| DB["db Pods<br/>app=db"]
  A -->|"UDP/TCP 53"| DNS["kube-dns<br/>kube-system"]
  C["any other Pod"] -.->|"blocked by<br/>default deny"| DB
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef sys fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class W,A,DB ok
  class IC,DNS sys
  class C bad
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. The namespace `shop` has `web` (port 8080 behind a Service on 80), `db` (port 5432), and two test Pods, `api` (`app=api`) and `client` (`app=client`). `outsider` runs in `default`. Each test is `wget -T 3` through the Service name.

**The policies, applied in four steps:**

```yaml
# 1. default-deny-ingress: selects every Pod in shop, allows nothing in
spec: {podSelector: {}, policyTypes: [Ingress]}
# 2a. web-from-anywhere-in-cluster
spec:
  podSelector: {matchLabels: {app: web}}
  policyTypes: [Ingress]
  ingress: [{from: [{namespaceSelector: {}}], ports: [{port: 8080, protocol: TCP}]}]
# 2b. db-from-api
spec:
  podSelector: {matchLabels: {app: db}}
  policyTypes: [Ingress]
  ingress: [{from: [{podSelector: {matchLabels: {app: api}}}], ports: [{port: 5432, protocol: TCP}]}]
# 3. default-deny-egress: {podSelector: {}, policyTypes: [Egress]}
# 4a. allow-dns-egress: all Pods may reach kube-dns Pods in kube-system on UDP and TCP 53
# 4b. api-egress-to-db: app=api may reach app=db on TCP 5432
```

Policy 2a's ports are the Pod's port, 8080, not the Service port, 80: policies apply to Pods, after the Service has translated the address.

**Results after each step:**

| Test | No policy | 1 | 1 + 2 | 1–3 | 1–4 |
| --- | --- | --- | --- | --- | --- |
| client → web | OK | refused | OK | `bad address` | refused |
| client → db | OK | refused | refused | `bad address` | refused |
| api → db | OK | refused | OK | `bad address` | **OK** |
| outsider → web | OK | refused | OK | OK | OK |
| api → DNS lookup | OK | OK | OK | refused | OK |

What the table shows:
- **Step 1** closed every path into `shop`, but not DNS, which is egress to another namespace.
- **Step 3**, default-deny egress, broke name resolution: `wget: bad address 'db:5432'`. This is the classic outage.
- **Step 4** fixed DNS, and `api → db` works because both its egress and the database's ingress allow it. `client → web` is now refused, because `client` has no egress rule except DNS: both ends must allow the connection.

Blocked connections failed fast with `Connection refused` in about a second, because this controller rejects packets. Other implementations may drop them silently, which shows up as a timeout instead.

## What changes if…

**Follow-up:** “A teammate wrote a policy to allow ‘Pods labelled `role: client` in namespaces labelled `team: payments`’, but security says Pods from every namespace can now get in. What's the likely bug?”

<details>
<summary>Answer</summary>

Almost certainly the selectors are in two list items instead of one:

```yaml
ingress:
- from:
  - namespaceSelector: {matchLabels: {team: payments}}
  - podSelector: {matchLabels: {role: client}}      # separate item: OR
```

The leading `-` on `podSelector` makes it a second, separate source. That allows all Pods in `team: payments` namespaces, **or** Pods labelled `role: client` in the policy's own namespace. The intended rule has both selectors in one element:

```yaml
ingress:
- from:
  - namespaceSelector: {matchLabels: {team: payments}}
    podSelector: {matchLabels: {role: client}}      # same item: AND
```

The Kubernetes docs show exactly this pair and call the difference out. To catch it, test from a Pod that should be denied, not only from one that should be allowed, and review policies with a visualiser or policy tests in CI (continuous integration).

**Common mistake:** testing only the allowed path. A policy that allows too much passes every positive test.

</details>

## Practice and references

**Exercise:** After step 4 above, the `client` Pod can't reach `web` any more, although `web` allows ingress from every namespace. Explain why, and write the smallest policy that fixes it without opening `client`'s egress to everything.

<details>
<summary>Answer key</summary>

`client` is isolated for egress by `default-deny-egress`, and its only egress rule allows DNS. A connection needs both the source's egress and the destination's ingress to allow it, so `web`'s permissive ingress isn't enough. Add an egress rule for `client`:

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: client-egress-to-web, namespace: shop}
spec:
  podSelector: {matchLabels: {app: client}}
  policyTypes: [Egress]
  egress:
  - to: [{podSelector: {matchLabels: {app: web}}}]
    ports: [{port: 8080, protocol: TCP}]
```

Use port 8080, the Pod's port, not the Service's 80. In the k3s v1.37.4 run, `client → web` changed from `OK` with no egress policy to `Connection refused` after default-deny egress plus DNS, and back to `OK` once this policy was applied, while `client → db` stayed refused. The same both-ends rule is why `api → db` needed a matching egress policy. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Network Policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/) — Reading goal: understand isolation, additive rules, selectors and default policies.
- Official: [Declare network policy](https://kubernetes.io/docs/tasks/administer-cluster/declare-network-policy/) — Reading goal: practise writing and testing a policy.
- Official: [Network plugins](https://kubernetes.io/docs/concepts/extend-kubernetes/compute-storage-net/network-plugins/) — Reading goal: see why enforcement depends on the plugin.
- Official: [Well-known labels](https://kubernetes.io/docs/reference/labels-annotations-taints/) — Reading goal: find `kubernetes.io/metadata.name` and other standard labels.
- Study: [K3s networking services](https://docs.k3s.io/networking/networking-services) — Reading goal: see how k3s embeds a network policy controller.

**Related:** [F-039 Service types and Ingress](../01-foundations/F-039-kubernetes-service-types-and-ingress.md) · [F-034 Pod, Deployment and Service](../01-foundations/F-034-kubernetes-pod-deployment-service.md)
