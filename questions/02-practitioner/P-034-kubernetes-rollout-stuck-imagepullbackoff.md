# P-034 · A Kubernetes rollout is stuck on ImagePullBackOff

> “A deploy went out ten minutes ago. The pipeline is still waiting on `kubectl rollout status`, and one new Pod says `ImagePullBackOff`. Users seem fine. Walk me through what you do.”

**ID:** P-034 · **Band:** Practitioner · **Technology:** Kubernetes · **Style:** Incident · **Roles:** SRE, DevOps · **Domains:** Reliability · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **You explain why users are fine:** the rolling update keeps old Pods serving while the new one can't start.
- **You read the exact pull error** in the Pod events, and tell a missing tag (`NotFound`) apart from an authentication problem (`401` or `403`) or a network problem.
- **You know the Deployment won't fix itself.** After `progressDeadlineSeconds` it reports `ProgressDeadlineExceeded`, but Kubernetes takes no further action.
- **You roll back first, then fix:** `kubectl rollout undo`, then correct the tag or the credentials, with the pipeline failing on the stalled rollout.
- **Prevention:** build once and deploy by immutable digest, check the image exists before deploying, and record a change cause.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, why users are fine: a rolling update with the default settings only removes old Pods once new ones are available. The new Pod can't even start, so all the old ones are still serving. I still treat it as an incident, because the deploy is stuck and the next change will pile on top.

I'd look at the events of the failing Pod with `kubectl describe pod`. ImagePullBackOff only means 'pulling failed and the kubelet is waiting before it retries'. The reason is in the `Failed to pull image` event. `NotFound` means the tag or repository doesn't exist: usually a typo, or a tag the build never pushed. A `401` or `403` means a credentials problem, such as a missing or expired `imagePullSecret`. A timeout points at the network or the registry.

Then I'd roll back with `kubectl rollout undo deployment/pay`, which scales the previous ReplicaSet back up and removes the broken Pod, and check `rollout status`. Kubernetes won't do that on its own. After the progress deadline it just sets the `Progressing` condition to false, with reason `ProgressDeadlineExceeded`.

Finally, fix the cause and the process: push the right tag or fix the secret, have the pipeline deploy the digest it just built, and make `rollout status` with a timeout fail the pipeline, with a rollback.”

</details>

## How it works and why

**What ImagePullBackOff means.** The kubelet asks the container runtime to pull the image. If that fails, the container stays in `Waiting` with `ErrImagePull`, then `ImagePullBackOff` while the kubelet waits. The delay grows with each attempt, up to a compiled-in limit of 300 seconds. The real reason is always in the events.

| Event message contains | Likely cause | Fix |
| --- | --- | --- |
| `NotFound` | Tag or repository doesn't exist | Correct the tag; check the build pushed it |
| `401 Unauthorized`, `403 Forbidden`, `failed to authorize` | No credentials or wrong ones | Add or renew the `imagePullSecret`, or the node's registry credentials |
| `i/o timeout`, `TLS handshake timeout` | Network or registry outage | Check egress, proxies and the registry's status |

**Why users are unaffected.** With the default `RollingUpdate` strategy, `maxUnavailable` and `maxSurge` are both 25%. For 3 replicas, the Deployment may add one extra Pod and may not remove any old Pod until a new one is available. The new Pod never becomes available, so the old ones stay.

**What the Deployment does.** When no progress is made for `progressDeadlineSeconds`, 600 by default, the `Progressing` condition becomes `False` with reason `ProgressDeadlineExceeded`. The docs are explicit that Kubernetes takes no action on a stalled Deployment other than reporting this condition. Higher-level tools, or your pipeline, must act on it.

**Image references.** Tags can be moved to point at different images; digests are hashes of the image's content and are immutable. Deploying by digest means the cluster runs exactly what was built and tested.

The diagram shows the stuck state, and how the rollback returns to the old ReplicaSet.

```mermaid
flowchart LR
  D["Deployment pay<br/>replicas: 3"] -->|"new template"| RN["ReplicaSet pay-69767758f<br/>image tag typo"]
  D -->|"old template"| RO["ReplicaSet pay-7769d98c44<br/>3 Pods serving"]
  RN -->|"creates 1 Pod"| PN["Pod: ImagePullBackOff<br/>NotFound"]
  PN -->|"never available"| X["Rollout stalls<br/>ProgressDeadlineExceeded"]
  X -->|"kubectl rollout undo"| RO
  classDef ctrl fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class D ctrl
  class RN,PN,X bad
  class RO good
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker, with `progressDeadlineSeconds` lowered to 60 to save time.

**Deploy a bad tag:**

```text
$ kubectl set image deploy/pay nginx=nginx:1.29-alpine-typo
$ kubectl get deploy pay
NAME   READY   UP-TO-DATE   AVAILABLE
pay    3/3     1            3
$ kubectl get pods -l app=pay
NAME                   READY   STATUS             RESTARTS
pay-69767758f-xckm8    0/1     ImagePullBackOff   0
pay-7769d98c44-4hztd   1/1     Running            0
pay-7769d98c44-dp4px   1/1     Running            0
pay-7769d98c44-xxtjk   1/1     Running            0
$ kubectl rollout status deploy/pay --timeout=10s
Waiting for deployment "pay" rollout to finish: 1 out of 3 new replicas have been updated...
error: timed out waiting for the condition
```

**Read the reason** (events abridged and put in time order):

```text
$ kubectl describe pod pay-69767758f-xckm8
  Normal   Pulling    kubelet  Pulling image "nginx:1.29-alpine-typo"
  Warning  Failed     kubelet  Failed to pull image "nginx:1.29-alpine-typo": rpc error: code = NotFound
                               desc = failed to pull and unpack image "docker.io/library/nginx:1.29-alpine-typo" ...
  Warning  Failed     kubelet  Error: ErrImagePull
  Normal   BackOff    kubelet  Back-off pulling image "nginx:1.29-alpine-typo"
  Warning  Failed     kubelet  Error: ImagePullBackOff
```

For comparison, a Pod using an image from a registry that needs credentials, `ghcr.io/example-org/private-app:1.0`, failed differently: `failed to authorize: failed to fetch anonymous token: unexpected status from GET request to https://ghcr.io/token?...: 403 Forbidden`.

**After the deadline, and the rollback:**

```text
$ kubectl get deploy pay -o jsonpath='{range .status.conditions[*]}{.type}={.status} {.reason}{"\n"}{end}'
Available=True MinimumReplicasAvailable
Progressing=False ProgressDeadlineExceeded
$ kubectl rollout undo deploy/pay
deployment.apps/pay rolled back
$ kubectl rollout status deploy/pay
deployment "pay" successfully rolled out
$ kubectl get rs -l app=pay
NAME             DESIRED   CURRENT   READY
pay-69767758f    0         0         0
pay-7769d98c44   3         3         3
```

The Deployment stayed `Available=True` throughout, which is why users noticed nothing. It never rolled back by itself.

## What changes if…

**Follow-up:** “It's not one Deployment: after a registry credential was rotated, every new Pod across 40 services fails with `401`. Running Pods are fine. What happened, and how do you fix it safely?”

<details>
<summary>Answer</summary>

Running containers already have their images, so they keep working. Every new pull uses the old credential and fails: new deploys, scale-ups, and Pods rescheduled after a node is drained or fails. That last group makes this urgent, because a node failure now turns into lost capacity.

Fix, in order:
1. **Confirm the scope.** Find which Secret or node credential the Pods use: `imagePullSecrets` in the Pod spec, the ServiceAccount's `imagePullSecrets`, or a node-level credential provider.
2. **Update the credential in one place**, for example the `kubernetes.io/dockerconfigjson` Secret in each namespace, or the credential provider configuration. Test with one throwaway Pod that pulls an image not yet cached on its node.
3. **Pause risky operations**, such as node upgrades or drains, until pulls work again.
4. **Prevent a repeat:** rotate with an overlap, where the new credential works before the old one is revoked; prefer short-lived credentials issued automatically to nodes or workloads over long-lived static tokens; and alert on `ErrImagePull` events across the cluster.

**Common mistake:** testing the fix with a Pod on a node that already has the image cached. With the default `IfNotPresent` pull policy it may not pull at all, so it proves nothing.

</details>

## Practice and references

**Exercise:** `kubectl rollout history deploy/pay` shows revisions `2`, `3` and `4 nginx 1.28 for TLS fix`. Revision 4 is broken. You need the earlier image `nginx:1.29-alpine`. How do you find which revision has it, roll back to exactly that one, and what will the history show afterwards?

<details>
<summary>Answer key</summary>

Inspect each revision, then roll back to it by number:

```text
$ kubectl rollout history deploy/pay --revision=3 | grep Image
    Image:	nginx:1.29-alpine
$ kubectl rollout undo deploy/pay --to-revision=3
$ kubectl rollout history deploy/pay
REVISION  CHANGE-CAUSE
2         <none>
4         nginx 1.28 for TLS fix
5         <none>
```

In a real run on k3s v1.37.4, revision 3 disappeared and came back as revision 5: rolling back reuses that ReplicaSet and gives it the next number. That's why the earlier rollback had turned revision 1 into 3. `CHANGE-CAUSE` comes from the `kubernetes.io/change-cause` annotation, set here with `kubectl annotate`. Without it, history shows `<none>`, so set it in your pipeline. The number of old ReplicaSets kept is `revisionHistoryLimit`, 10 by default. It runs on a local cluster with no cost.

</details>

**References**

- Official: [Images](https://kubernetes.io/docs/concepts/containers/images/) — Reading goal: understand ImagePullBackOff, pull policies, digests and private registries.
- Official: [Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/) — Reading goal: learn progress deadlines, rollback and revision history.
- Official: [Pull an image from a private registry](https://kubernetes.io/docs/tasks/configure-pod-container/pull-image-private-registry/) — Reading goal: see how to create and use an `imagePullSecret`.
- Official: [kubectl rollout](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_rollout/) — Reading goal: know the rollout subcommands for status, history and undo.
- Study: [Debug Pods](https://kubernetes.io/docs/tasks/debug/debug-application/debug-pods/) — Reading goal: practise reading Pod status and events.

**Related:** [F-035 failing readiness probe](../01-foundations/F-035-kubernetes-failing-readiness-probe.md) · [F-036 CrashLoopBackOff](../01-foundations/F-036-kubernetes-crashloopbackoff.md)
