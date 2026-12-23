# F-045 · Reading a Key Vault secret with a managed identity

> “Our app on an Azure VM reads a database password from a config file. Show me how you'd move it to Key Vault so the app reads the secret with no stored credentials at all.”

**ID:** F-045 · **Band:** Foundations · **Technology:** Azure · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform, SRE · **Domains:** Security · **Verified:** 2026-12-23

[← Foundations index](README.md)

## What I’m listening for

- **Managed identity removes the bootstrap secret.** Azure gives the VM an identity in Microsoft Entra ID, and the app gets tokens from a local endpoint instead of storing a client secret.
- **System-assigned or user-assigned.** The first is tied to one resource's lifecycle. The second is a standalone resource you can attach to several resources.
- **Authorisation is separate from authentication.** The identity also needs a role on the vault: **Key Vault Secrets User** (read secret contents) at the narrowest scope, on a vault that uses the Azure RBAC permission model.
- **Code uses the SDK's credential chain**, such as `DefaultAzureCredential`, so the same code works on a laptop (developer login) and in Azure (managed identity).
- **Expect a delay** of up to about 10 minutes after a role assignment, and know how to read the error when a credential isn't available.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd do it in four steps.

First, I'd put the password in Key Vault as a secret, say `db-password`, in a vault that uses the Azure RBAC permission model.

Second, I'd enable a managed identity for the VM. If only this VM needs it, a system-assigned identity is simplest: it's created with the VM and deleted with it. If several VMs or a scale set share the same access, I'd use a user-assigned identity.

Third, I'd grant that identity the built-in **Key Vault Secrets User** role on the vault itself, not on the subscription. That role reads secret contents and nothing else. I'd do it in Bicep or Terraform, not by hand.

Fourth, I'd change the app to use the Azure SDK: `DefaultAzureCredential` and `SecretClient`, then `get_secret('db-password')`. On the VM, the credential gets a token from the Instance Metadata Service at 169.254.169.254, which only works from inside the VM, so there's no secret to leak. On a developer laptop, the same code uses their Azure CLI login.

Then I'd delete the password from the config file and rotate it, because the old value has been sitting on disk and probably in backups. If the app gets a 403 straight after the role assignment, I'd wait a few minutes, because role assignments can take up to 10 minutes to take effect.”

</details>

## How it works and why

**Managed identity types.**
- **System-assigned:** enabled on a resource such as a VM. Azure creates a special service principal tied to that resource's lifecycle and deletes it when the resource is deleted. Only that resource can use it to request tokens.
- **User-assigned:** created as a standalone Azure resource and assigned to one or more resources. Its lifecycle is independent.

**Getting a token on the VM.**
- Code on the VM calls the Instance Metadata Service (IMDS) endpoint: `GET http://169.254.169.254/metadata/identity/oauth2/token?api-version=2018-02-01&resource=...` with the header `Metadata: true`.
- For Key Vault, the resource is `https://vault.azure.net`. The SDK does this for you.

**Authorising the read.**
- Key Vault has a control plane (managing the vault) and a data plane (reading keys, secrets and certificates). Data plane access uses either Azure RBAC or the legacy access policies.
- With RBAC, the built-in role **Key Vault Secrets User** (ID `4633458b-17de-408a-b874-0445c86b69e6`) can read secret contents. **Key Vault Secrets Officer** can do anything with secrets except manage permissions, which is far more than an app needs.
- Microsoft recommends a vault per application per environment, with roles assigned at the vault scope. Per-secret assignments are possible but are recommended only for exceptions.

**The credential chain.** `DefaultAzureCredential` is a preconfigured chain. It tries, in order, environment variables, workload identity, managed identity, developer tools such as the Azure CLI, and others, and uses the first one that works.

The diagram shows the path from the app to the secret.

```mermaid
flowchart LR
  APP["App on VM<br/>DefaultAzureCredential"] -->|"1. token request<br/>Metadata: true"| IMDS["IMDS<br/>169.254.169.254"]
  IMDS -->|"2. token for<br/>vault.azure.net"| APP
  APP -->|"3. GET secret<br/>bearer token"| KV["Key Vault<br/>(RBAC model)"]
  KV -->|"4. checks role:<br/>Key Vault Secrets User"| RBAC["Role assignment<br/>scope: this vault"]
  KV -->|"5. secret value"| APP
  classDef app fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef idp fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef vault fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef role fill:#fef3c7,stroke:#d97706,color:#78350f
  class APP app
  class IMDS idp
  class KV vault
  class RBAC role
```

## Worked example

Everything below ran locally. Nothing was deployed to Azure.

**Step 1: the role assignment as code.** `kv-reader.bicep` grants an existing identity read access to one vault:

```bicep
@description('Name of an existing key vault that uses the Azure RBAC permission model')
param vaultName string

@description('Principal ID of the app\'s managed identity')
param principalId string

// Key Vault Secrets User: read secret contents
var secretsUserRoleId = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: vaultName
}

resource readSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, principalId, secretsUserRoleId)
  scope: vault
  properties: {
    roleDefinitionId: secretsUserRoleId
    principalId: principalId
    principalType: 'ServicePrincipal'
  }
}
```

`az bicep build --file kv-reader.bicep --stdout` (Bicep 0.50.24, offline) compiled it with no warnings. The `resources` section of the real output:

```json
{
  "type": "Microsoft.Authorization/roleAssignments",
  "apiVersion": "2022-04-01",
  "scope": "[resourceId('Microsoft.KeyVault/vaults', parameters('vaultName'))]",
  "name": "[guid(resourceId('Microsoft.KeyVault/vaults', parameters('vaultName')), parameters('principalId'), variables('secretsUserRoleId'))]",
  "properties": {
    "roleDefinitionId": "[variables('secretsUserRoleId')]",
    "principalId": "[parameters('principalId')]",
    "principalType": "ServicePrincipal"
  }
}
```

Two details matter. `scope` is the vault, so the identity can read nothing else. `guid(...)` gives a deterministic name, so re-running the deployment doesn't create a duplicate assignment.

**Step 2: the app code**, following Microsoft's Python quickstart:

```python
import os
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

vault_url = f"https://{os.environ['KEY_VAULT_NAME']}.vault.azure.net"
client = SecretClient(vault_url=vault_url, credential=DefaultAzureCredential())
print(client.get_secret("db-password").name)
```

**Step 3: what failure looks like.** In a plain `python:3.13-slim` container (azure-identity 1.27.1, no Azure login, no IMDS), asking the credential for a Key Vault token gave this real output, shortened:

```text
ClientAuthenticationError
DefaultAzureCredential failed to retrieve a token from the included credentials.
Attempted credentials:
	EnvironmentCredential: ... Environment variables are not fully configured.
	WorkloadIdentityCredential: ... Missing required arguments: 'tenant_id', 'client_id', 'token_file_path'.
	ManagedIdentityCredential: ManagedIdentityCredential authentication unavailable, no response from the IMDS endpoint.
	SharedTokenCacheCredential: ... No accounts were found in the cache.
	AzureCliCredential: Azure CLI not found on path
	...
```

It took about 2 seconds. That list is the most useful debugging output you'll get. "No response from the IMDS endpoint" on a VM means the managed identity isn't reachable from where the code runs. On a laptop, it means you should run `az login`.

One surprise from the same lab: `get_secret` against a made-up vault name failed with a DNS error *before* any token request, because the Key Vault client contacts the vault first to learn how to authenticate. A typo in the vault name therefore shows up as a name-resolution error, not an authentication error.

**Step 4: clean up.** Remove the password from the config file and rotate it in the database, since the old value may be in backups and images.

## What changes if…

**Follow-up:** “The app now gets *403 Forbidden* from Key Vault. Authentication clearly worked. What do you check?”

<details>
<summary>Answer</summary>

A 403 means the token was valid but the identity isn't allowed to do this:
- **Timing.** If the role was just assigned, wait. Role assignment changes can take up to 10 minutes to take effect.
- **Permission model.** The Key Vault RBAC roles only work on vaults using the Azure RBAC permission model. If the vault still uses access policies, the role assignment does nothing; either add an access policy or migrate the vault to RBAC.
- **The right identity.** If the VM has a system-assigned *and* user-assigned identities, check which one the code uses. With several user-assigned identities, the app must pass the client ID of the one you granted.
- **The right scope and role.** Is the assignment on this vault, and is it a role with secret read (Secrets User), not Key Vault Reader, which reads vault metadata but not secret contents?
- **Network rules.** If the vault's firewall restricts access, check that the VM's network or private endpoint is allowed.

**Common mistake:** granting Contributor on the resource group to "fix" it. Contributor is a control-plane role that lets the identity change the vault's settings. Microsoft warns that someone with Contributor on a vault can grant themselves data access by setting an access policy, so it's far more dangerous than the read role the app needs.

</details>

## Practice and references

**Exercise:** Two VMs in a scale set and one Azure Functions app, all part of the same application, need the same three secrets. A separate, fourth application needs only one of those secrets. Choose identity types, vaults and role assignment scopes, and explain what happens to each identity when a VM is deleted.

<details>
<summary>Answer key</summary>

- **Shared access:** one user-assigned identity attached to the scale set and the Functions app, with Key Vault Secrets User on the vault. One assignment to manage, and it survives VMs being replaced.
- **Fourth app:** its own identity (system-assigned is fine) and, following Microsoft's "vault per application per environment" advice, its own vault holding the one secret it needs, with Key Vault Secrets User at that vault. A role scoped to the single secret in the shared vault also works, but Microsoft recommends per-secret assignments only for exceptions.
- **Deletion:** deleting a VM doesn't delete the user-assigned identity, because it's a standalone resource. A system-assigned identity is deleted with its resource, so its role assignments no longer grant anything. Clean up those orphaned assignments.

</details>

**References**

- Official: [Managed identities for Azure resources](https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/overview) — Reading goal: compare system-assigned and user-assigned identities and their lifecycles.
- Official: [Use managed identities on a VM to acquire an access token](https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/how-to-use-vm-token) — Reading goal: see the IMDS request and the `Metadata: true` header.
- Official: [Grant applications access to Key Vault using Azure RBAC](https://learn.microsoft.com/en-us/azure/key-vault/general/rbac-guide) — Reading goal: learn the Key Vault data plane roles and the RBAC permission model.
- Official: [Key Vault Python quickstart for secrets](https://learn.microsoft.com/en-us/azure/key-vault/secrets/quick-create-python) — Reading goal: read the `DefaultAzureCredential` and `SecretClient` sample.
- Official: [Troubleshoot Azure RBAC](https://learn.microsoft.com/en-us/azure/role-based-access-control/troubleshooting) — Reading goal: learn why role assignments can take up to 10 minutes to apply.
- Study: [Credential chains in the Azure Identity library for Python](https://learn.microsoft.com/en-us/azure/developer/python/sdk/authentication/credential-chains) — Reading goal: understand the order of `DefaultAzureCredential` and when to build a narrower chain.

**Related:** [F-006 Instance role instead of access keys](F-006-instance-role-instead-of-access-keys.md) · [P-042 Ansible Vault secrets](../02-practitioner/P-042-ansible-vault-secrets.md)
