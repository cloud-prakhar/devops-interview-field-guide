# P-048 · GKE Workload Identity Federation: reading Cloud Storage without keys

> “A team runs a reports service on GKE. It reads from a Cloud Storage bucket using a service account key file stored as a Kubernetes Secret. Security wants the key gone. Show me how you'd switch it to Workload Identity Federation for GKE, and how you'd check it works.”

**ID:** P-048 · **Band:** Practitioner · **Technology:** Google Cloud · **Style:** Hands-on · **Roles:** Cloud Platform, DevOps · **Domains:** Security · **Also:** Kubernetes · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **How it works:** the cluster has a workload identity pool (`PROJECT_ID.svc.id.goog`); the **GKE metadata server** on each node intercepts credential requests from pods and returns tokens for the pod's Kubernetes ServiceAccount (KSA). Application Default Credentials (ADC) in the client libraries pick that up, so the code needs no key.
- **Two ways to authorise:**
  - grant IAM roles **directly to the KSA** using its principal identifier (`principal://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/PROJECT_ID.svc.id.goog/subject/ns/NAMESPACE/sa/KSA_NAME`);
  - or **link the KSA to an IAM service account** (annotation `iam.gke.io/gcp-service-account` plus `roles/iam.workloadIdentityUser`), for services where direct federation has limitations.
- **Enablement:** always on in Autopilot; in Standard, enable it on the cluster (`--workload-pool`) and node pools (`--workload-metadata=GKE_METADATA`).
- **Identity sameness:** the same namespace and KSA name in different clusters of the same project are the **same identity** to IAM.
- **Clean up:** delete the key Secret *and* the key itself, and check no code path still reads `GOOGLE_APPLICATION_CREDENTIALS`.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Workload Identity Federation for GKE lets a pod authenticate as its Kubernetes ServiceAccount without any key. Each node runs the GKE metadata server; when the app's Google client library asks for credentials, the metadata server returns a token tied to the pod's KSA.

The steps:

First, make sure it's enabled. On Autopilot it always is. On Standard, I'd update the cluster with `--workload-pool=PROJECT_ID.svc.id.goog` and make sure node pools use `--workload-metadata=GKE_METADATA`.

Second, give the reports service its own KSA, say `reports` in namespace `reports`, and point the Deployment at it.

Third, grant access on the bucket only. The simplest way is to grant `roles/storage.objectViewer` on the bucket directly to the KSA's principal identifier. If a service the app uses doesn't support direct federation well, I'd instead create an IAM service account, grant it the role, allow the KSA to impersonate it with `roles/iam.workloadIdentityUser`, and annotate the KSA.

Fourth, remove the key: drop the Secret mount and the `GOOGLE_APPLICATION_CREDENTIALS` variable, redeploy, and confirm reads still work. Only then delete the Secret and disable and delete the key in IAM.

To check, I'd exec into the pod and ask the metadata server which identity it sees, and check audit logs for the bucket reads.

One gotcha: IAM sees the same namespace and KSA name in any cluster in this project's pool as the same identity. So a `reports/reports` KSA in a test cluster in the same project would get production bucket access too. Keep namespaces and projects distinct.”

</details>

## How it works and why

**What enabling it does.**
- Creates a fixed workload identity pool for the project: `PROJECT_ID.svc.id.goog`.
- Registers the cluster as an identity provider in that pool.
- Deploys the **GKE metadata server** on every node, which intercepts credential requests from workloads.
- Grants nothing by itself: you still create IAM policies.

**Authorising.**
- **Direct:** grant roles to the principal `principal://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/PROJECT_ID.svc.id.goog/subject/ns/NAMESPACE/sa/KSA_NAME`. The token is a federated token from Security Token Service; some services have limitations with it.
- **Linked to an IAM service account:** grant the IAM service account the roles, allow `serviceAccount:PROJECT_ID.svc.id.goog[NAMESPACE/KSA_NAME]` to use `roles/iam.workloadIdentityUser` on it, and annotate the KSA with `iam.gke.io/gcp-service-account`. Both the allow policy and the annotation are required.

**Application Default Credentials.** ADC searches in order: the `GOOGLE_APPLICATION_CREDENTIALS` variable, a local credentials file, then the attached service account from the metadata server. A leftover `GOOGLE_APPLICATION_CREDENTIALS` pointing at the old key file wins over the metadata server, so it must be removed.

**Identity sameness.** Workloads with the same namespace and KSA name in clusters that share a pool (same project) are the same identity to IAM, and IAM doesn't distinguish which cluster made the call.

The diagram shows the token path.

```mermaid
flowchart LR
  APP["reports pod<br/>KSA reports/reports"] -->|"ADC: credential request"| MD["GKE metadata server<br/>(on the node)"]
  MD -->|"exchange via<br/>Security Token Service"| STS["Federated token for<br/>the KSA principal"]
  STS --> MD
  MD -->|"access token"| APP
  APP -->|"read objects"| GCS["Cloud Storage bucket<br/>objectViewer for KSA principal"]
  KEY["Old key Secret +<br/>GOOGLE_APPLICATION_CREDENTIALS"] -.->|"must be removed:<br/>ADC checks it first"| APP
  classDef pod fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef idp fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef res fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class APP pod
  class MD,STS idp
  class GCS res
  class KEY bad
```

## Worked example

**Step 1: the commands** (from Google's guide; not run here, because they change a real project):

```bash
# Standard clusters only (Autopilot always has it)
gcloud container clusters update reports-cluster --location=europe-west2 \
  --workload-pool=shop-prod.svc.id.goog

kubectl create serviceaccount reports --namespace reports

gcloud storage buckets add-iam-policy-binding gs://<reports-bucket> \
  --role=roles/storage.objectViewer \
  --member=principal://iam.googleapis.com/projects/123456789012/locations/global/workloadIdentityPools/shop-prod.svc.id.goog/subject/ns/reports/sa/reports
```

Then set `serviceAccountName: reports` in the Deployment, and delete the Secret volume and the `GOOGLE_APPLICATION_CREDENTIALS` variable.

**Step 2: what the app's library does.** The code doesn't change: it calls `google.auth.default()`. To see what ADC does, I ran google-auth 2.43.0 in a plain container twice. The second run used a tiny local HTTP server standing in for the metadata server (it hands out a dummy token; it isn't Google's code). Real output:

```text
== 1. laptop-like: no credentials, no metadata server
DefaultCredentialsError: Your default credentials were not found. To set up Application Default Credentials, see https://cloud.google.com/docs/authentication/external/set-up-adc for more information.
== 2. pod-like: metadata server answers (stand-in for the GKE metadata server)
metadata request: /  Metadata-Flavor=Google
metadata request: /computeMetadata/v1/project/project-id  Metadata-Flavor=Google
metadata request: /computeMetadata/v1/instance/service-accounts/default/?recursive=true  Metadata-Flavor=Google
metadata request: /computeMetadata/v1/instance/service-accounts/default/token?scopes=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fdevstorage.read_only  Metadata-Flavor=Google
credential type: google.auth.compute_engine.credentials.Credentials
project: shop-prod | service account: orders-api@shop-prod.iam.gserviceaccount.com
token starts with: ya29.dummy | key file used: none
```

What it shows:
- **No key file anywhere:** the library found a metadata server, read the project and service account info, and fetched a token with the requested scope.
- **Every request carries `Metadata-Flavor: Google`.** That header is how a metadata server tells genuine requests apart. If you test from a pod, add it to your `curl` too.
- **Without a metadata server or key, ADC fails clearly.** Seeing this error inside a GKE pod usually means Workload Identity Federation isn't enabled on that node pool.

**Step 3: verify in the cluster** (illustrative commands):

```bash
kubectl -n reports exec deploy/reports -- sh -c \
  'curl -s -H "Metadata-Flavor: Google" http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/email'
```

Then read an object through the app, and confirm in Cloud Storage data-access audit logs that the request's principal is the KSA principal, not the old key's service account.

**Step 4: remove the key for good:** delete the Kubernetes Secret, then disable the key in IAM, wait a few days for anything that still used it to show up in errors, and delete it.

## What changes if…

**Follow-up:** “The platform team wants a staging cluster in the same project, with the same namespace names. Is that safe?”

<details>
<summary>Answer</summary>

Not with these grants:
- **Identity sameness:** both clusters belong to the project's single pool, so `reports/reports` in staging *is* the same principal as `reports/reports` in production. Staging pods would get the production bucket access.
- **Better options:**
  - put staging in its own project (its own pool), which is the cleanest separation;
  - or use different namespace or KSA names in staging, so the principal differs;
  - or link KSAs to separate IAM service accounts per environment, with `workloadIdentityUser` granted only to the right namespace's KSA.
- **Audit existing grants** for principals that would accidentally match the new cluster's workloads.

**Common mistake:** assuming the cluster is part of the identity. It isn't: IAM doesn't distinguish which cluster in the pool made the call.

</details>

## Practice and references

**Exercise:** After the change, the pod logs `403 ... does not have storage.objects.get access`. List four things you'd check, in order.

<details>
<summary>Answer key</summary>

1. **Which identity is calling:** query the metadata server from the pod (with `Metadata-Flavor: Google`), and check whether `GOOGLE_APPLICATION_CREDENTIALS` is still set (ADC would use the old key first).
2. **The pod's KSA:** `serviceAccountName` in the running pod spec matches the KSA in the IAM binding (namespace too).
3. **The binding:** the principal identifier uses the project **number**, the right pool and the exact namespace and KSA; the role is on the right bucket.
4. **Enablement:** on Standard, the node pool uses `GKE_METADATA`; otherwise the pod reaches the node's metadata and gets the node's service account instead.

</details>

**References**

- Official: [Authenticate to Google Cloud APIs from GKE workloads](https://cloud.google.com/kubernetes-engine/docs/how-to/workload-identity) — Reading goal: follow the setup, the principal identifier format and the linked service account alternative.
- Official: [About Workload Identity Federation for GKE](https://cloud.google.com/kubernetes-engine/docs/concepts/workload-identity) — Reading goal: understand the metadata server, Security Token Service and identity sameness.
- Official: [How Application Default Credentials works](https://cloud.google.com/docs/authentication/application-default-credentials) — Reading goal: learn the ADC search order.
- Official: [Use IAM permissions on buckets](https://cloud.google.com/storage/docs/access-control/using-iam-permissions) — Reading goal: grant a role on a single bucket.
- Study: [About VM metadata](https://cloud.google.com/compute/docs/metadata/querying-metadata) — Reading goal: learn how to query the metadata server and the `Metadata-Flavor` header.

**Related:** [P-044 AKS, ACR and workload identity](P-044-azure-aks-acr-workload-identity.md) · [P-013 GitHub Actions OIDC to AWS](P-013-github-actions-oidc-to-aws.md)
