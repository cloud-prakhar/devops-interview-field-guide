# F-037 · ConfigMap versus Secret in Kubernetes

> “Your app needs a log level and a database password. How would you give each of them to a Pod in Kubernetes, and what actually protects the password?”

**ID:** F-037 · **Band:** Foundations · **Technology:** Kubernetes · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Security, Reliability · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **ConfigMaps hold non-confidential settings; Secrets hold confidential ones.** Both are key-value objects, and a Pod can use either as environment variables or as files in a volume.
- **A Secret is base64-encoded, not encrypted.** By default it's stored unencrypted in etcd, the cluster's data store. Protection comes from encryption at rest, RBAC (role-based access control) and limiting who can create Pods.
- **Updates behave differently by delivery method.** Mounted files update after a delay; environment variables and `subPath` mounts don't, so the Pod must restart.
- **You know the 1 MiB size limit** and the `immutable` field.
- **You keep secrets out of Git and images**, and you know that anyone who can create a Pod in a namespace can read that namespace's Secrets.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd put the log level in a ConfigMap and the password in a Secret. Both are simple key-value objects. The Pod can read them as environment variables, with `configMapKeyRef` or `secretKeyRef`, or as files from a volume. I prefer files for secrets, because environment variables leak more easily, into crash dumps or child processes, for example.

The important part is that a Secret isn't encrypted by itself. The value is just base64, and by default it's stored unencrypted in etcd. Anyone with `get secrets` in the namespace can read it, and so can anyone who can create a Pod there, because they can mount it. So what protects it is: encryption at rest for etcd, tight RBAC on Secrets, and not letting everyone create Pods. Many teams also keep the real value in an external store, such as a cloud secrets manager, and sync it in.

One operational detail: if I change a ConfigMap, mounted files update after a short delay, but environment variables don't. The Pod has to be restarted, which I'd do with `kubectl rollout restart`.”

</details>

## How it works and why

**Side by side.**

| | ConfigMap | Secret |
| --- | --- | --- |
| Meant for | Non-confidential settings | Passwords, tokens, keys |
| Stored as | Plain text | base64 in `data` (you can write plain text in `stringData`) |
| Encrypted in etcd by default? | No | No: you must enable encryption at rest |
| Size limit | 1 MiB | 1 MiB |
| As a volume on the node | Written to the node's disk | Held in `tmpfs` (memory), deleted with the Pod |

**What the docs say about Secret safety.** Secrets are stored unencrypted in etcd by default. Anyone with API access can retrieve or modify a Secret, and anyone authorised to create a Pod in a namespace can use that to read any Secret in that namespace, including indirectly, by creating a Deployment. The recommended minimum steps: enable encryption at rest, use least-privilege RBAC, restrict Secret access to specific containers, and consider an external secret store.

**How updates reach a Pod.**
- **Volume mount:** the kubelet, the agent on each node, updates the files eventually. The delay can be as long as the kubelet sync period plus its cache propagation delay.
- **Environment variables:** never updated. They're read once when the container starts.
- **`subPath` mount:** never updated either.
- **`immutable: true`:** the data can't be changed at all. This protects against accidental edits and significantly reduces load on the API server, because the watches for it are closed. To change it, create a new object with a new name.

The diagram shows the two delivery paths, and which one picks up a change without a restart.

```mermaid
flowchart LR
  CM["ConfigMap app-config<br/>LOG_LEVEL"] -->|"env at container start"| E["Environment variable<br/>frozen until restart"]
  CM -->|"volume, kubelet syncs"| F["/etc/app/LOG_LEVEL<br/>updates after a delay"]
  S["Secret app-secret<br/>DB_PASSWORD"] -->|"volume on tmpfs"| SF["/etc/secret/DB_PASSWORD<br/>mode 0400"]
  R["RBAC + encryption at rest"] -->|"protects"| S
  classDef cfg fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef sec fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef out fill:#dcfce7,stroke:#15803d,color:#14532d
  class CM cfg
  class S,R sec
  class E,F,SF out
```

## Worked example

All real runs on a local single-node k3s cluster (Kubernetes v1.37.4) in Docker. The password is a placeholder.

**Create both objects, and see that base64 is not encryption:**

```text
$ kubectl create configmap app-config --from-literal=LOG_LEVEL=info --from-literal=FEATURE_X=off
$ kubectl create secret generic app-secret --from-literal=DB_PASSWORD='s3cr3t-example'
$ kubectl get secret app-secret -o jsonpath='{.data.DB_PASSWORD}'
czNjcjN0LWV4YW1wbGU=
$ kubectl get secret app-secret -o jsonpath='{.data.DB_PASSWORD}' | base64 -d
s3cr3t-example
```

**A Pod that uses them three ways.** It reads `LOG_LEVEL` as an environment variable, as a file from a ConfigMap volume at `/etc/app`, and as a single file through `subPath`. The Secret is mounted at `/etc/secret` with `defaultMode: 0400`:

```yaml
env:
- name: LOG_LEVEL
  valueFrom: {configMapKeyRef: {name: app-config, key: LOG_LEVEL}}
volumeMounts:
- {name: cfg, mountPath: /etc/app}
- {name: cfg, mountPath: /etc/single/LOG_LEVEL, subPath: LOG_LEVEL}
- {name: sec, mountPath: /etc/secret, readOnly: true}
volumes:
- {name: cfg, configMap: {name: app-config}}
- {name: sec, secret: {secretName: app-secret, defaultMode: 0400}}
```

```text
$ kubectl exec cfg -- sh -c 'mount | grep -E "/etc/secret|/etc/app"'
/dev/sdd on /etc/app type ext4 (ro,...)
tmpfs on /etc/secret type tmpfs (ro,...)
$ kubectl exec cfg -- stat -L -c '%a %U' /etc/secret/DB_PASSWORD
400 root
```

**Change the ConfigMap and watch each copy:**

```text
$ kubectl patch configmap app-config -p '{"data":{"LOG_LEVEL":"debug"}}'
# polled every 3 seconds: the volume file changed after about 63 seconds
$ kubectl exec cfg -- sh -c 'echo env=$LOG_LEVEL file=$(cat /etc/app/LOG_LEVEL) subpath=$(cat /etc/single/LOG_LEVEL)'
env=info file=debug subpath=info
```

Only the volume file changed. The environment variable and the `subPath` file kept the old value.

**An immutable ConfigMap refuses changes:**

```text
$ kubectl patch configmap frozen -p '{"data":{"A":"2"}}'
The ConfigMap "frozen" is invalid: data: Forbidden: field is immutable when `immutable` is set
```

## What changes if…

**Follow-up:** “Someone says ‘we commit our Secret YAML to Git, it's fine, it's encoded’. How do you respond, and what would you put in place?”

<details>
<summary>Answer</summary>

It isn't fine. base64 is an encoding that anyone can reverse with `base64 -d`, as the worked example shows. A Secret manifest in Git means the password is in the repository history for good, so the first step is to rotate the password, not just delete the file.

Then pick one pattern so it doesn't happen again:
- **An external secret store**, such as AWS Secrets Manager, Azure Key Vault or Google Secret Manager, with a controller or the Secrets Store CSI (Container Storage Interface) driver bringing the value into the cluster. Git holds only a reference.
- **Encrypted manifests**, where only the cluster can decrypt the committed file.

In the cluster itself: enable encryption at rest for Secrets, give `get`/`list` on Secrets only to the workloads and people who need it, and remember that the right to create Pods in a namespace is effectively the right to read its Secrets.

**Common mistake:** treating "it's a Secret object" as the protection. The object type changes how Kubernetes handles the data on nodes, but on its own it encrypts nothing.

</details>

## Practice and references

**Exercise:** A Deployment reads `LOG_LEVEL` with `envFrom` from a ConfigMap. You change the ConfigMap from `debug` to `warn`, but the app still logs at debug level, even several minutes later. Explain why, and fix it without deleting anything.

<details>
<summary>Answer key</summary>

Environment variables are read once, when the container starts, and Kubernetes never updates them in a running container. Restart the Pods with a rollout:

```text
$ kubectl rollout restart deployment/envapp
$ kubectl exec deploy/envapp -- sh -c 'echo LOG_LEVEL=$LOG_LEVEL'
LOG_LEVEL=warn
```

In a real run on k3s v1.37.4, the variable still said `debug` after the patch and said `warn` after the restart. `rollout restart` works by adding a `kubectl.kubernetes.io/restartedAt` annotation to the Pod template, which counts as a change, so the Deployment rolls out new Pods gradually. Better long-term options: read settings from a mounted file the app reloads, or include a hash of the ConfigMap in the Pod template so a config change triggers a rollout. It runs on a local cluster with no cost.

</details>

**References**

- Official: [ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/) — Reading goal: learn the ways to use a ConfigMap and how updates reach Pods.
- Official: [Secrets](https://kubernetes.io/docs/concepts/configuration/secret/) — Reading goal: understand why Secrets are not encrypted by default and the steps to use them safely.
- Official: [Good practices for Kubernetes Secrets](https://kubernetes.io/docs/concepts/security/secrets-good-practices/) — Reading goal: see the recommended controls for Secret access.
- Official: [Encrypting confidential data at rest](https://kubernetes.io/docs/tasks/administer-cluster/encrypt-data/) — Reading goal: understand how etcd encryption is configured.
- Study: [Configure a Pod to use a ConfigMap](https://kubernetes.io/docs/tasks/configure-pod-container/configure-pod-configmap/) — Reading goal: practise each way of consuming a ConfigMap.

**Related:** [F-034 Pod, Deployment and Service](F-034-kubernetes-pod-deployment-service.md) · [F-036 CrashLoopBackOff](F-036-kubernetes-crashloopbackoff.md)
