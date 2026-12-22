# P-038 · Ingress returns 502, 503 or 504

> “Users report errors from our site. The Ingress controller is returning a mix of 502, 503 and 504, and we see a burst of 502s on every deploy. How do you tell these apart and fix each one?”

**ID:** P-038 · **Band:** Practitioner · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Networking, Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **These codes come from the proxy, not the app.** The Ingress controller is reporting what happened when it tried to reach a backend.
- **Each code points at a layer:** 503 is often no ready endpoints, 502 a failed or refused connection, 504 a backend too slow for the proxy's timeout. Exact mappings vary by controller.
- **You check endpoints, ports and timeouts in order**, with `kubectl get endpointslices`, the Service's `targetPort`, and the controller's logs.
- **You know why deploys cause 502s:** a terminating Pod keeps getting traffic until every proxy has seen it leave the EndpointSlice. A short `preStop` sleep closes that gap.
- **You don't "fix" 504 by raising timeouts everywhere.**

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“All three come from the Ingress controller, which is a reverse proxy, so the question is what happened between it and the backend Pods.

A 503 usually means the controller had nowhere to send the request: the Service has no ready endpoints. I'd check `kubectl get endpointslices -l kubernetes.io/service-name=<svc>`. Empty means the selector doesn't match, or no Pod is passing readiness.

A 502 means it tried and the connection failed, or the backend returned something invalid. A wrong `targetPort` is the classic case: endpoints exist, but nothing listens on that port, so the connection is refused. A crashing Pod gives the same result.

A 504 means the backend accepted the connection but didn't answer before the proxy's timeout. Then I'd look at the app's latency, and only adjust the timeout for routes that are legitimately slow.

The 502s on every deploy are a known race. When a Pod is deleted, the kubelet starts shutting it down at the same time as the control plane removes it from the EndpointSlices. The proxies learn about that slightly later, so for a moment they still send requests to a Pod that has stopped listening. A `preStop` hook that sleeps a few seconds keeps the Pod serving until everyone has caught up.”

</details>

## How it works and why

**Mapping codes to causes.** These are typical; check your controller's documentation, because each one maps errors in its own way.

| Code | What the proxy saw | Common causes | First check |
| --- | --- | --- | --- |
| 503 Service Unavailable | No usable backend | Empty EndpointSlice: selector typo, no ready Pods | `kubectl get endpointslices -l kubernetes.io/service-name=<svc>` |
| 502 Bad Gateway | Connection failed or invalid response | Wrong `targetPort`, Pod crashed or shutting down, protocol mismatch such as HTTP to an HTTPS port | Service `targetPort` against the container's port; Pod restarts |
| 504 Gateway Timeout | No response before the proxy's timeout | Slow app or dependency, long-running request | App latency; the controller's timeout setting |

**Termination and the 502 race.** From the Kubernetes docs: when a Pod is deleted, at the same time as the kubelet starts graceful shutdown, the control plane evaluates whether to remove the Pod from EndpointSlices. Every kube-proxy and Ingress controller then has to observe that change. If the container stops accepting connections immediately on SIGTERM, requests routed in that short window fail.

A `preStop` hook runs before the container is sent SIGTERM. The built-in `sleep` handler, run by the kubelet, simply waits, so the app keeps serving while the endpoint removal spreads. The total must fit within `terminationGracePeriodSeconds`, 30 seconds by default.

**Timeouts are controller settings.** In Traefik, the forwarding `responseHeaderTimeout` defaults to `0s`, meaning no timeout, so Traefik waits indefinitely unless you configure one. Other controllers and cloud load balancers may use a finite default. Know yours.

The diagram follows a request to the point where each code is produced.

```mermaid
flowchart LR
  U["Client"] -->|"HTTPS"| IC["Ingress controller<br/>reverse proxy"]
  IC -->|"no ready endpoints"| E503["503"]
  IC -->|"connect to Pod IP:targetPort"| P["Backend Pod"]
  P -->|"connection refused<br/>or Pod shutting down"| E502["502"]
  P -->|"no response before<br/>proxy timeout"| E504["504"]
  P -->|"response"| OK["200"]
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class U,IC,P ctrl
  class E502,E503,E504 bad
  class OK good
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker, with Traefik v3.7.1 as the Ingress controller. One Ingress for `lab.example.test` routes four paths to four Services:
- `good`: correct.
- `wrongport`: selects the same Pods, but `targetPort` is 8080 where the app listens on 5678.
- `noeps`: its selector has a typo, `app: goood`.
- `slow`: a small Python server that sleeps for the number of seconds in the path.

```text
$ for p in /good /wrongport /noeps /2; do wget -S -qO- --header 'Host: lab.example.test' http://<lb-ip>$p; done
/good        HTTP/1.1 200 OK
/wrongport   HTTP/1.1 502 Bad Gateway
/noeps       HTTP/1.1 503 Service Unavailable
/2           HTTP/1.1 200 OK            # 2-second response; Traefik has no response timeout by default
```

**Making a 504 appear.** With a Traefik `ServersTransport` setting `forwardingTimeouts.responseHeaderTimeout: 5s`, attached to the `slow` Service by annotation:

```text
/2    HTTP/1.1 200 OK            after 2s
/10   HTTP/1.1 504 Gateway Timeout  after 5s
```

**502s on deploy.** A loop sent requests to `/good`, with 3 replicas, for 45 seconds while `kubectl rollout restart deploy/good` ran:

| Run | `preStop` | 200 OK | 502 |
| --- | --- | --- | --- |
| 1 | none | 33,906 | 20 |
| 2 | none | 33,905 | 22 |
| 3 | `sleep: {seconds: 5}` | 33,328 | 0 |
| 4 | `sleep: {seconds: 5}` | 37,451 | 0 |

About 0.06% of requests failed without the hook. That's small, but it happens on every deploy, and it's usually where "random 502s" come from.

## What changes if…

**Follow-up:** “One endpoint generates a large report and takes about 90 seconds. Through the Ingress it fails with 504 after 60 seconds. A colleague wants to raise the controller's global timeout to 5 minutes. What do you think?”

<details>
<summary>Answer</summary>

I'd push back on a global change. A long timeout everywhere means that when a dependency hangs, every proxy connection waits 5 minutes instead of failing fast, connections pile up, and a small slowdown becomes an outage.

Better options:
- **Make it asynchronous.** The request starts a job and returns `202 Accepted` with a status URL. The client polls, or gets notified, and downloads the finished report. This is the robust fix, and it also survives Pod restarts.
- **If it must stay synchronous**, raise the timeout only for that route, using the controller's per-route or per-Service setting, as the Traefik `ServersTransport` above does, and check every hop: any cloud load balancer in front also has an idle timeout.
- **Measure:** record the endpoint's latency distribution, so you set a timeout from data and notice when it grows.

**Common mistake:** raising one timeout and forgetting the others. The shortest timeout on the path wins, whether it's the cloud load balancer, the Ingress controller or the app server.

</details>

## Practice and references

**Exercise:** Add a `preStop` hook to the `good` Deployment that sleeps 5 seconds, using the built-in `sleep` handler, then repeat the rolling-restart test. What happens to the 502 count, and what must you check about `terminationGracePeriodSeconds`?

<details>
<summary>Answer key</summary>

```yaml
spec:
  template:
    spec:
      containers:
      - name: http-echo
        lifecycle:
          preStop:
            sleep: {seconds: 5}
```

In two real runs on k3s v1.37.4 with Traefik, the 502 count went from 20 and 22 to **0** and **0**. During the 5-second sleep the Pod is already being removed from the EndpointSlice but keeps serving, so Traefik has time to stop sending it traffic before the app gets SIGTERM.

The sleep counts against `terminationGracePeriodSeconds`, 30 seconds by default. The sleep plus the app's own graceful shutdown must fit inside it, or the kubelet kills the container. Keep the sleep short, a few seconds, because it also slows every rollout and scale-down. The `sleep` handler runs in the kubelet, so it works even in images with no shell, like this one. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Termination of Pods](https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/) — Reading goal: understand how endpoint removal and graceful shutdown overlap.
- Official: [Container lifecycle hooks](https://kubernetes.io/docs/concepts/containers/container-lifecycle-hooks/) — Reading goal: learn the `preStop` hook and its `sleep` handler.
- Official: [EndpointSlices](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/) — Reading goal: see how ready and terminating endpoints are represented.
- Official: [Debug Services](https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/) — Reading goal: practise the checks for a Service that doesn't respond.
- Study: [Traefik ServersTransport reference](https://doc.traefik.io/traefik/reference/routing-configuration/kubernetes/crd/http/serverstransport/) — Reading goal: see one controller's forwarding timeouts and their defaults.

**Related:** [F-039 Service types and Ingress](../01-foundations/F-039-kubernetes-service-types-and-ingress.md) · [F-035 failing readiness probe](../01-foundations/F-035-kubernetes-failing-readiness-probe.md)
