# P-044 · AKS, ACR and workload identity without stored secrets

> “Design how an AKS cluster pulls images from Azure Container Registry and how the pods in it reach Key Vault and Storage, with no passwords or keys stored in the cluster. Several teams share the cluster.”

**ID:** P-044 · **Band:** Practitioner · **Technology:** Azure · **Style:** Architecture · **Roles:** Cloud Platform, DevOps · **Domains:** Architecture, Security · **Also:** Kubernetes · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **Two separate identities with two separate jobs.** The **kubelet identity** (on the node pool) pulls images and needs `AcrPull` on the registry. Each **workload** gets its own user-assigned managed identity for calling Azure APIs.
- **How Microsoft Entra Workload ID works:** the cluster's OIDC issuer signs a projected service account token. A **federated identity credential** on the managed identity trusts tokens with a specific issuer, subject (`system:serviceaccount:<namespace>:<name>`) and audience (`api://AzureADTokenExchange`). Entra ID exchanges that token for an access token.
- **The wiring:** service account annotation `azure.workload.identity/client-id`, pod label `azure.workload.identity/use: "true"`, and the webhook injects `AZURE_FEDERATED_TOKEN_FILE` and related variables, which `DefaultAzureCredential` reads.
- **Multi-team isolation:** one identity per workload, scoped roles, and the subject pinned to one namespace and service account.
- **Limits and failure modes:** at most 20 federated identity credentials per identity; missing label means no injection; subject typos mean `AADSTS` errors.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“There are two different problems here, and I'd solve them with two different identities.

**Image pulls** are done by the kubelet on each node, not by the app. AKS has a kubelet managed identity, and attaching the registry, `az aks update --attach-acr`, grants that identity `AcrPull` on the registry. No image pull secrets in any namespace.

**Pods calling Azure APIs** use Microsoft Entra Workload ID. I'd enable the cluster's OIDC issuer and the workload identity add-on. For each workload, say the orders API, I'd create a user-assigned managed identity and give it only what it needs, for example Key Vault Secrets User on the orders vault and Storage Blob Data Reader on one container.

Then I'd add a federated identity credential on that identity. It says: trust tokens from this cluster's issuer, with subject `system:serviceaccount:orders:orders-api` and audience `api://AzureADTokenExchange`. In the cluster, the orders-api service account is annotated with the identity's client ID, and the pod has the label `azure.workload.identity/use: "true"`. The webhook mounts a projected token and sets `AZURE_FEDERATED_TOKEN_FILE`; the Azure SDK's `DefaultAzureCredential` exchanges it for an Entra token.

For several teams, each team's identities trust only their namespace's service accounts, so team B can't use team A's identity even on the same nodes. I'd manage all of this in Terraform or Bicep, and I'd watch the limit of 20 federated credentials per identity if one identity is reused across many clusters.”

</details>

## How it works and why

**Image pulls: kubelet identity.** The AKS-ACR integration assigns the `AcrPull` role to the managed identity of the cluster's agent pool (the kubelet identity). There's one exception: ACR registries using the "RBAC Registry + ABAC Repository Permissions" mode need the Container Registry Repository Reader role assigned manually, not `--attach-acr`.

**Pod identity: workload identity federation.**
1. Enable the cluster's OIDC issuer and Microsoft Entra Workload ID (`--enable-oidc-issuer --enable-workload-identity`).
2. Create a user-assigned managed identity and grant it Azure roles.
3. Create a federated identity credential with the cluster's issuer URL, the subject `system:serviceaccount:<namespace>:<service-account>`, and the audience `api://AzureADTokenExchange`.
4. Annotate the service account with `azure.workload.identity/client-id`.
5. Label the pod template `azure.workload.identity/use: "true"`. Only labelled pods are mutated by the webhook, which projects the token and sets environment variables including `AZURE_FEDERATED_TOKEN_FILE`.

The Azure Identity libraries read `AZURE_FEDERATED_TOKEN_FILE` themselves. Microsoft warns not to hard-code the token path, because the mount path is an implementation detail.

**Limits to design around.**
- A user-assigned managed identity can have at most 20 federated identity credentials. Each (issuer, subject) pair needs one. Ten clusters × two namespaces for one identity uses the whole allowance.
- Changes to service account annotations need a pod restart to take effect.

The diagram shows both flows.

```mermaid
flowchart LR
  subgraph AKS["AKS cluster"]
    KUBELET["kubelet<br/>(kubelet identity)"]
    POD["orders-api pod<br/>label use=true"]
    SA["ServiceAccount orders/orders-api<br/>client-id annotation"]
  end
  KUBELET -->|"pull image<br/>AcrPull"| ACR["Azure Container Registry"]
  SA -->|"projected token<br/>aud api://AzureADTokenExchange"| POD
  POD -->|"1. present token"| ENTRA["Microsoft Entra ID"]
  FIC["Federated credential on<br/>id-orders: issuer + subject"] -->|"trust rule"| ENTRA
  ENTRA -->|"2. access token for id-orders"| POD
  POD -->|"3. call with token"| KV["Key Vault / Storage<br/>(roles on id-orders)"]
  classDef node fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef idp fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef res fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef trust fill:#fef3c7,stroke:#d97706,color:#78350f
  class KUBELET,POD,SA node
  class ENTRA idp
  class ACR,KV res
  class FIC trust
```

## Worked example

**What the token Entra ID checks actually contains.** I ran a local k3s v1.33.6 cluster (no Azure) and created the service account and pod the way the webhook would wire them, with a projected token for the Entra audience:

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: orders-api
  namespace: shop
  annotations:
    azure.workload.identity/client-id: 00000000-0000-0000-0000-000000000000
---
apiVersion: v1
kind: Pod
metadata:
  name: orders-api
  namespace: shop
  labels:
    azure.workload.identity/use: "true"
spec:
  serviceAccountName: orders-api
  containers:
  - name: app
    image: busybox:1.37
    command: ["sleep", "3600"]
    volumeMounts:
    - name: azure-token
      mountPath: /var/run/secrets/azure/tokens
      readOnly: true
  volumes:
  - name: azure-token
    projected:
      sources:
      - serviceAccountToken:
          path: azure-identity-token
          audience: api://AzureADTokenExchange
          expirationSeconds: 3600
```

(On AKS you'd *not* write the volume yourself: the webhook adds it to labelled pods. I wrote it here only because k3s has no webhook.)

Decoding the token's payload gave this real output:

```text
{
 "iss": "https://kubernetes.default.svc.cluster.local",
 "sub": "system:serviceaccount:shop:orders-api",
 "aud": [
  "api://AzureADTokenExchange"
 ]
}
lifetime_s 3600
kubernetes.io keys ['namespace', 'node', 'pod', 'serviceaccount']
```

These three claims are exactly what the federated identity credential matches:
- `iss` must equal the credential's issuer. On AKS that's the cluster's public OIDC issuer URL; this local cluster's issuer is internal, which is why it couldn't be used with Entra ID.
- `sub` must equal the credential's subject. A pod using a different service account or namespace gets a different `sub`, so it can't use this identity.
- `aud` must equal the credential's audience.

The cluster also served its discovery document at `/.well-known/openid-configuration` (issuer, `jwks_uri`, RS256). Entra ID uses the public equivalent to fetch the keys that verify the token's signature.

**The Azure side** (from Microsoft's deployment guide; not run here):

```bash
az identity federated-credential create --name fic-aks-prod-orders \
  --identity-name id-orders --resource-group rg-orders \
  --issuer "$AKS_OIDC_ISSUER" \
  --subject system:serviceaccount:orders:orders-api \
  --audience api://AzureADTokenExchange
```

**Team layout** (illustrative):

| Team | Namespace | Identity | Roles | Federated credential subjects |
| --- | --- | --- | --- | --- |
| Orders | `orders` | `id-orders` | Key Vault Secrets User on `kv-orders`; Storage Blob Data Reader on one container | `system:serviceaccount:orders:orders-api` per cluster |
| Payments | `payments` | `id-payments` | Key Vault Secrets User on `kv-payments` | `system:serviceaccount:payments:payments-api` per cluster |

## What changes if…

**Follow-up:** “A pod gets `AADSTS70021: No matching federated identity record found for presented assertion`. How do you debug it?”

<details>
<summary>Answer</summary>

Compare the token with the federated credential, claim by claim:
- **Decode the token** inside the pod (from the file in `AZURE_FEDERATED_TOKEN_FILE`) and read `iss`, `sub` and `aud`.
- **Issuer:** must exactly match the cluster's OIDC issuer URL (copy it from the cluster, don't retype it). A rebuilt or new cluster has a different issuer, so its workloads need their own credentials.
- **Subject:** typos in namespace or service account names are the most common cause. A Helm chart that renames the service account breaks it.
- **Audience:** must be `api://AzureADTokenExchange` for direct federation.
- **Was the webhook applied?** If the pod lacks the `azure.workload.identity/use: "true"` label, no variables are injected and the SDK falls back to other credentials. Service account annotation changes need a pod restart.
- **Timing:** Microsoft notes that requests in the first minutes after adding a federated credential can fail with this same AADSTS70021 error while caches update. Wait and retry before changing anything.

**Common mistake:** giving every team's pods the kubelet identity (or one shared identity) "to keep it simple". Then any pod on any node can do anything that identity can, which defeats the multi-team isolation.

</details>

## Practice and references

**Exercise:** The platform team runs three AKS clusters (blue, green and dr) and wants the orders API to work in all of them. Ten other services follow the same pattern. How many federated identity credentials does `id-orders` need, and what happens if you try to share one identity across all eleven services?

<details>
<summary>Answer key</summary>

- **`id-orders`:** three credentials, one per cluster issuer, each with subject `system:serviceaccount:orders:orders-api`.
- **One shared identity for eleven services:** 11 subjects × 3 issuers = 33 credentials, over the limit of 20 per identity. Worse, every service would get every other service's permissions.
- **Better:** one identity per service, three credentials each. Generate them in Terraform or Bicep from a list of clusters, so adding a cluster adds a credential to every identity automatically.

</details>

**References**

- Official: [Use Microsoft Entra Workload ID on AKS](https://learn.microsoft.com/en-us/azure/aks/workload-identity-overview) — Reading goal: learn the labels, annotations and injected environment variables.
- Official: [Deploy and configure an AKS cluster with Workload ID](https://learn.microsoft.com/en-us/azure/aks/workload-identity-deploy-cluster) — Reading goal: follow the steps to create the identity and the federated credential.
- Official: [Integrate Azure Container Registry with AKS](https://learn.microsoft.com/en-us/azure/aks/cluster-container-registry-integration) — Reading goal: understand `--attach-acr`, `AcrPull` and the ABAC exception.
- Official: [Workload identity federation considerations](https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-considerations) — Reading goal: learn the limit of 20 federated credentials and how matching works.
- Study: [Kubernetes service account token volume projection](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/#serviceaccount-token-volume-projection) — Reading goal: understand projected tokens, audiences and expiry.

**Related:** [P-013 GitHub Actions OIDC to AWS](P-013-github-actions-oidc-to-aws.md) · [P-034 Kubernetes rollout stuck on ImagePullBackOff](P-034-kubernetes-rollout-stuck-imagepullbackoff.md) · [S-039 Kubernetes multi-tenant namespace security](../03-senior/S-039-kubernetes-multi-tenant-namespace-security.md)
