# F-039 · Service types and the path from the internet to a Pod

> “Walk me through how a request from a user's browser reaches a Pod in Kubernetes. Where do ClusterIP, NodePort, LoadBalancer and Ingress fit in?”

**ID:** F-039 · **Band:** Foundations · **Technology:** Kubernetes · **Style:** Architecture · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Networking, Architecture · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **ClusterIP is the default and is internal only.** NodePort opens the same port on every node. LoadBalancer asks the environment for an external load balancer. ExternalName is just a DNS alias.
- **The types build on each other:** a LoadBalancer Service also has a node port and a cluster IP.
- **Ingress is HTTP routing by host and path**, and it needs an Ingress controller running in the cluster. The Ingress object alone does nothing.
- **You know Ingress is frozen** and that the Kubernetes project now recommends Gateway API for new work.
- **You can trace the hops:** DNS, the cloud load balancer, the controller, the Service, then the Pod.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“There are layers. Every Service gets a ClusterIP by default: a stable virtual IP that only works inside the cluster. That's what other Pods use.

To reach it from outside, a NodePort Service opens one port, from 30000 to 32767 by default, on every node, and forwards it to the Service. A LoadBalancer Service goes one step further: the cloud integration creates a real load balancer, gives it an external IP, and points it at those node ports or straight at Pods. Each LoadBalancer Service usually means one cloud load balancer, which costs money.

For HTTP, you normally don't give every app its own load balancer. You run an Ingress controller, which is itself exposed with one LoadBalancer Service, and you write Ingress rules: this host and path go to that Service. So the path is: DNS resolves the name to the load balancer, the load balancer sends traffic to the controller, the controller matches host and path, and forwards to the backend Service's Pods.

For new designs I'd look at Gateway API, which the Kubernetes project now recommends over Ingress, because Ingress is frozen. It splits the gateway owned by the platform team from the routes owned by app teams.”

</details>

## How it works and why

**The Service types.**

| Type | Reachable from | Typical use |
| --- | --- | --- |
| ClusterIP (default) | Inside the cluster only | Service-to-service traffic |
| NodePort | Any node's IP on a port from 30000–32767 | Simple labs, or behind your own load balancer |
| LoadBalancer | An external IP from the cloud or a load-balancer add-on | Exposing one Service, or an Ingress controller |
| ExternalName | Returns a DNS alias, no proxying | Giving an outside hostname an in-cluster name |

Kubernetes itself doesn't provide the load balancer for the LoadBalancer type. A cloud provider's integration creates one, or an add-on does it on your own hardware. The local k3s cluster used below runs an add-on called ServiceLB.

**Ingress.** An Ingress maps hosts and paths to Services. It only handles HTTP and HTTPS. An Ingress controller, such as Traefik or a cloud provider's controller, watches Ingress objects and does the routing. `ingressClassName` says which controller should handle the object. With `pathType: Prefix`, matching is done by path element, and when several paths match, the longest wins.

**Gateway API.** The Kubernetes docs now recommend Gateway API instead of Ingress. Ingress is frozen: it stays generally available and won't be removed, but it gets no new features. Gateway API is role-oriented: a platform team owns the `Gateway`, and app teams attach `HTTPRoute` objects to it.

The diagram traces one request for `shop.example.test/api/orders` through the layers, as tested below.

```mermaid
flowchart LR
  U["Browser"] -->|"DNS: shop.example.test"| LB["LoadBalancer Service<br/>traefik · 172.17.0.2:80"]
  LB -->|"to controller Pods"| IC["Traefik Ingress controller"]
  IC -->|"host + /api"| SA["Service api<br/>ClusterIP 10.43.33.164"]
  IC -->|"host + /"| SS["Service shop<br/>ClusterIP 10.43.124.131"]
  SA -->|"EndpointSlice"| PA["api Pods"]
  SS -->|"EndpointSlice"| PS["shop Pods"]
  classDef edge fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef pod fill:#dcfce7,stroke:#15803d,color:#14532d
  class U,LB edge
  class IC,SA,SS ctrl
  class PA,PS pod
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker, with the Traefik v3.7.1 Ingress controller exposed through ServiceLB. `example.test` is a reserved test domain, so requests set the `Host` header.

**Two apps, each with a ClusterIP Service, and a NodePort for one of them:**

```text
$ kubectl create deployment shop --image=hashicorp/http-echo:1.0 --replicas=2 -- /http-echo -text=shop -listen=:5678
$ kubectl create deployment api  --image=hashicorp/http-echo:1.0 --replicas=2 -- /http-echo -text=api  -listen=:5678
$ kubectl expose deploy shop --port=80 --target-port=5678
$ kubectl expose deploy api  --port=80 --target-port=5678
$ kubectl get svc shop api shop-np
NAME      TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)
shop      ClusterIP   10.43.124.131   <none>        80/TCP
api       ClusterIP   10.43.33.164    <none>        80/TCP
shop-np   NodePort    10.43.45.236    <none>        80:30080/TCP
$ kubectl -n kube-system get svc traefik
NAME      TYPE           CLUSTER-IP     EXTERNAL-IP   PORT(S)
traefik   LoadBalancer   10.43.172.85   172.17.0.2    80:32360/TCP,443:31173/TCP
```

The LoadBalancer Service for Traefik also got node ports, 32360 and 31173, and a cluster IP: the types build on each other.

**One Ingress, two paths:**

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: web}
spec:
  ingressClassName: traefik
  rules:
  - host: shop.example.test
    http:
      paths:
      - {path: /api, pathType: Prefix, backend: {service: {name: api, port: {number: 80}}}}
      - {path: /, pathType: Prefix, backend: {service: {name: shop, port: {number: 80}}}}
```

```text
$ wget -qO- http://127.0.0.1:30080/                                         # NodePort
shop
$ wget -qO- --header 'Host: shop.example.test' http://172.17.0.2/
shop
$ wget -qO- --header 'Host: shop.example.test' http://172.17.0.2/api/orders
api
$ wget -S -qO- --header 'Host: other.example.test' http://172.17.0.2/
  HTTP/1.1 404 Not Found
```

`/api/orders` went to `api`, because `/api` is the longest matching prefix. A host that no rule matches got a 404 from the controller.

## What changes if…

**Follow-up:** “Your company has 30 small web apps, and each has `type: LoadBalancer`. What would you change, and why?”

<details>
<summary>Answer</summary>

On a cloud provider, each LoadBalancer Service usually creates its own cloud load balancer, so that's about 30 load balancers, each with an hourly charge, its own IP, its own TLS (Transport Layer Security) certificate setup and its own firewall rules.

I'd move the HTTP apps behind one entry point:
- **One Ingress controller or Gateway**, exposed by a single LoadBalancer Service, with host- or path-based rules for each app.
- **The apps' Services become ClusterIP**, so they're no longer reachable from outside except through the controller.
- **TLS is handled in one place**, ideally with automated certificate renewal.
- **Non-HTTP services**, such as a TCP database proxy, may still need their own LoadBalancer, or Gateway API's TCP routes where your implementation supports them.

For new work I'd choose Gateway API, because Ingress is frozen, and Gateway API lets the platform team own the shared gateway while each app team manages its own routes.

**Common mistake:** thinking an Ingress object alone exposes anything. Without a controller watching it, nothing routes the traffic.

</details>

## Practice and references

**Exercise:** With the Ingress above, where should each of these requests go, according to the Kubernetes rules for `pathType: Prefix`? Then send them to your own controller and compare: `/apiv2`, `/api/`, `/API`.

<details>
<summary>Answer key</summary>

By the Kubernetes rules, `Prefix` matches whole path elements, split on `/`, and is case-sensitive:
- `/apiv2` → **shop**. `/api` doesn't match `/apiv2`, because it's only a string prefix, not an element prefix. The docs give the example that `/aaa/bbb` doesn't match `/aaa/bbbxyz`.
- `/api/` → **api**. A trailing slash still matches.
- `/API` → **shop**. Matching is case-sensitive.

In a real run on k3s with Traefik v3.7.1, `/api/` went to `api` and `/API` went to `shop`, as expected. But `/apiv2` also went to `api`. That controller treated the prefix as a plain string, which differs from the documented rule. The Ingress docs themselves note that controllers should all fit the reference specification but in reality operate slightly differently. The lesson: Ingress behaviour depends on the controller, so test edge cases on the one you run, and prefer patterns that can't be misread, such as `/api/` with a trailing slash. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Service](https://kubernetes.io/docs/concepts/services-networking/service/) — Reading goal: compare the Service types and how each is reached.
- Official: [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) — Reading goal: learn host and path rules, path matching, and why Ingress is frozen.
- Official: [Ingress controllers](https://kubernetes.io/docs/concepts/services-networking/ingress-controllers/) — Reading goal: understand why an Ingress needs a controller.
- Official: [Gateway API](https://kubernetes.io/docs/concepts/services-networking/gateway/) — Reading goal: see the role-oriented model that replaces Ingress for new work.
- Study: [K3s networking services](https://docs.k3s.io/networking/networking-services) — Reading goal: see how a small distribution provides Traefik and a LoadBalancer add-on.

**Related:** [F-034 Pod, Deployment and Service](F-034-kubernetes-pod-deployment-service.md) · [F-035 failing readiness probe](F-035-kubernetes-failing-readiness-probe.md)
