# S-036 · Slow external calls and a busy CoreDNS: the ndots problem

> “After moving a service onto Kubernetes, its calls to a third-party API are noticeably slower, CoreDNS CPU is high, and its logs are full of NXDOMAIN answers for odd names like `api.partner.com.default.svc.cluster.local`. What's happening, and how do you fix it?”

**ID:** S-036 · **Band:** Senior · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, Cloud Platform · **Domains:** Networking, Performance · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **You recognise the search list.** Pods get `ndots:5` and three cluster search domains, so a name with fewer than five dots is tried with each suffix before it's tried as written.
- **You can count the cost:** with A and AAAA queries, one external lookup becomes about 8 queries, 6 of them NXDOMAIN (non-existent domain).
- **You fix it at the right level:** a trailing dot in the hostname, `dnsConfig` with a lower `ndots` for that workload, caching in the app, and NodeLocal DNSCache for the cluster.
- **You know what lowering `ndots` breaks:** short in-cluster names such as `service.namespace` must still resolve.
- **You verify with evidence:** CoreDNS query logs or metrics before and after.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Those odd names are the clue. A Pod's `/etc/resolv.conf` lists search domains, `default.svc.cluster.local`, `svc.cluster.local` and `cluster.local`, and `options ndots:5`. The resolver only tries a name as written first if it has at least five dots. `api.partner.com` has two, so the resolver tries it with each search domain first, gets NXDOMAIN three times, and only then asks for the real name. Most resolvers also ask for both A and AAAA records, so one lookup becomes eight queries, and six are wasted. Multiply by every outbound call, and CoreDNS gets busy and every call pays extra latency.

I'd confirm it from the CoreDNS logs or by enabling its `log` plugin briefly, and count queries per lookup.

The fixes, from narrowest to widest. Use a fully qualified name with a trailing dot, `api.partner.com.`, in the client's config, which makes the resolver go straight to the absolute name. Or set `dnsConfig.options` with `ndots: 2` on that workload, so names with two or more dots are tried as written first. Keep connections and DNS results alive in the app, so it doesn't resolve on every request. And at cluster level, NodeLocal DNSCache puts a cache on every node, which cuts latency and avoids the conntrack races that cause occasional five-second DNS timeouts.

The risk with lowering `ndots` is short in-cluster names. `orders.payments` has one dot, so with `ndots: 2` it still uses the search list and works, but a name like `orders.payments.svc` would be tried as an absolute name first. I'd test the names the app really uses.”

</details>

## How it works and why

**The resolver rule.** From `resolv.conf(5)`: `ndots` sets how many dots must appear in a name before an initial absolute query is made. The glibc default is 1. Below that threshold, the name is tried with each search domain in turn until one matches.

**What Kubernetes sets.** With the default `dnsPolicy: ClusterFirst`, a Pod gets the cluster DNS server, a search list for its namespace, and `options ndots:5`. That makes short names convenient: `data.prod` resolves to the `data` Service in namespace `prod`. But every external name with fewer than five dots walks the whole search list first.

**Counting queries for `api.partner.com` (two dots) from namespace `default`:**

| Order | Name tried | Answer |
| --- | --- | --- |
| 1 | `api.partner.com.default.svc.cluster.local.` | NXDOMAIN |
| 2 | `api.partner.com.svc.cluster.local.` | NXDOMAIN |
| 3 | `api.partner.com.cluster.local.` | NXDOMAIN |
| 4 | `api.partner.com.` | Answer |

Each row is one A and one AAAA query, so 8 queries in total.

**Fixes.**
- **Trailing dot:** a name ending in `.` is absolute, and the search list is skipped.
- **`dnsConfig`:** per Pod, for example `options: [{name: ndots, value: "2"}]`. It merges with the cluster settings.
- **NodeLocal DNSCache:** a caching agent on each node. The docs list lower latency, skipping iptables DNAT (destination network address translation) and connection tracking to avoid conntrack races, and an optional upgrade to TCP towards CoreDNS.
- **CoreDNS `autopath`:** a server-side option that answers the search-path walk in one step. It needs the kubernetes plugin's `pods verified` mode, which needs substantially more memory because CoreDNS watches all Pods, and CoreDNS must see each Pod's own IP as the source of the query. Weigh it carefully.

The diagram shows the walk for one lookup and where each fix cuts it short.

```mermaid
flowchart LR
  A["App: getaddrinfo<br/>api.partner.com"] -->|"2 dots < ndots:5"| S1["+ default.svc.cluster.local<br/>NXDOMAIN"]
  S1 -->|"next suffix"| S2["+ svc.cluster.local<br/>NXDOMAIN"]
  S2 -->|"next suffix"| S3["+ cluster.local<br/>NXDOMAIN"]
  S3 -->|"finally absolute"| OK["api.partner.com.<br/>answer"]
  A -.->|"trailing dot or ndots:2<br/>skips the walk"| OK
  classDef app fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class A app
  class S1,S2,S3 bad
  class OK good
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. CoreDNS query logging was turned on with k3s's `coredns-custom` ConfigMap, adding the `log` plugin. The client is `python:3.12-slim`, which uses glibc's resolver, calling `socket.getaddrinfo`. `api.github.com` stands in for any external API.

**The Pod's resolver config:**

```text
$ kubectl exec py -- cat /etc/resolv.conf
search default.svc.cluster.local svc.cluster.local cluster.local
nameserver 10.43.0.10
options ndots:5
```

**One lookup of `api.github.com`, as CoreDNS logged it:**

```text
"AAAA IN api.github.com.default.svc.cluster.local." NXDOMAIN
"A IN api.github.com.default.svc.cluster.local."    NXDOMAIN
"AAAA IN api.github.com.svc.cluster.local."
"A IN api.github.com.svc.cluster.local."
"AAAA IN api.github.com.cluster.local."
"A IN api.github.com.cluster.local."
"A IN api.github.com."
"AAAA IN api.github.com."
```

Eight queries, six of them wasted.

**With a trailing dot, `api.github.com.`:** two queries, `AAAA IN api.github.com.` and `A IN api.github.com.`.

**Timing, 200 lookups each, from the same Pod:**

```text
api.github.com    0.75 ms per lookup
api.github.com.   0.19 ms per lookup
```

About four times slower, even on one idle node with CoreDNS caching the answers. On a busy cluster, with CoreDNS on other nodes, the gap and the CoreDNS load grow with every outbound call.

**With `dnsConfig` `ndots: 2`** on a new Pod, its `resolv.conf` showed `options ndots:2`, and `api.github.com` went straight to the two absolute queries. The short name `kubernetes` still resolved to `10.43.0.1`.

## What changes if…

**Follow-up:** “Besides the latency, some requests fail with a DNS timeout of almost exactly five seconds, a few times an hour. Is this the same problem?”

<details>
<summary>Answer</summary>

Related, but a different mechanism. A five-second delay is the resolver's default timeout before it retries. It means a query, or its answer, was lost. In Kubernetes a known cause is the node's connection tracking: DNS over UDP goes through iptables DNAT to the CoreDNS Service IP, and parallel A and AAAA queries from the same socket can race in conntrack, so one is dropped. The NodeLocal DNSCache docs describe this: skipping DNAT and connection tracking reduces conntrack races and stops UDP DNS entries filling the conntrack table.

What I'd do:
1. **Confirm it:** look for conntrack insert failures on the nodes, and DNS latency histograms at the five-second mark in client or CoreDNS metrics.
2. **Deploy NodeLocal DNSCache**, the structural fix: Pods talk to a local agent, and the agent can use TCP towards CoreDNS.
3. **Reduce query volume anyway**, using the `ndots` fixes above. Fewer queries mean fewer chances to race.
4. **Workload-level mitigations** where needed, such as the `single-request-reopen` resolver option for glibc clients. Test it, because it's resolver-specific.

**Common mistake:** scaling CoreDNS up and calling it fixed. More CoreDNS Pods doesn't stop packets being lost in conntrack on the client's node, and it doesn't remove the wasted queries.

</details>

## Practice and references

**Exercise:** A Pod in namespace `checkout` has `ndots: 2` set through `dnsConfig`. For each name, say whether the resolver tries the search list first or the absolute name first: (1) `payments`, (2) `payments.billing`, (3) `payments.billing.svc`, (4) `api.partner.com`. Which of these could break compared with the default `ndots: 5`?

<details>
<summary>Answer key</summary>

The rule is: fewer dots than `ndots` means search list first.
1. `payments`: 0 dots, **search list first** → `payments.checkout.svc.cluster.local`. Works.
2. `payments.billing`: 1 dot, **search list first** → `payments.billing.svc.cluster.local` on the second suffix. Works. In a real run on k3s v1.37.4 with `ndots: 2`, a one-dot name walked the search list exactly like this.
3. `payments.billing.svc`: 2 dots, **absolute first**. The public DNS returns NXDOMAIN for `payments.billing.svc.`, then the resolver falls back to the search list, finds `payments.billing.svc.cluster.local`, and it works, but every lookup now leaves the cluster first. That's slower, and it leaks internal names to upstream DNS.
4. `api.partner.com`: 2 dots, **absolute first**: this is the improvement.

So (3) is the one to watch. Use either short names, `payments.billing`, or full names with a trailing dot, `payments.billing.svc.cluster.local.`. It runs on a local cluster with no cost.

</details>

**References**

- Official: [DNS for Services and Pods](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/) — Reading goal: see the Pod's search list, `ndots:5`, `dnsPolicy` and `dnsConfig`.
- Official: [Using NodeLocal DNSCache](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/) — Reading goal: understand the latency and conntrack benefits of a per-node cache.
- Official: [resolv.conf(5)](https://man7.org/linux/man-pages/man5/resolv.conf.5.html) — Reading goal: read exactly how `ndots` and the search list work.
- Official: [CoreDNS autopath plugin](https://coredns.io/plugins/autopath/) — Reading goal: see the server-side alternative and its requirements.
- Official: [CoreDNS kubernetes plugin](https://coredns.io/plugins/kubernetes/) — Reading goal: see the `pods verified` requirement for autopath.
- Official: [CoreDNS log plugin](https://coredns.io/plugins/log/) — Reading goal: learn how to log queries while debugging.
- Study: [Debugging DNS resolution](https://kubernetes.io/docs/tasks/administer-cluster/dns-debugging-resolution/) — Reading goal: practise the standard DNS checks inside a cluster.

**Related:** [P-038 Ingress returns 502, 503 or 504](../02-practitioner/P-038-kubernetes-ingress-502-503-504.md) · [F-039 Service types and Ingress](../01-foundations/F-039-kubernetes-service-types-and-ingress.md)
