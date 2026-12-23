# S-044 · Application Gateway returns 502 after a certificate rotation

> “Last night the backend team rotated the TLS certificate on our API servers. This morning every request through Azure Application Gateway returns 502 Bad Gateway, and backend health shows all servers as unhealthy. The servers respond fine when you curl them directly. Walk me through finding and fixing it.”

**ID:** S-044 · **Band:** Senior · **Technology:** Azure · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Networking, Security, Reliability · **Verified:** 2026-12-23

[← Senior index](README.md)

## What I’m listening for

- **502 plus "all unhealthy" means the gateway has no healthy backend**, so you go to the backend health page and its error message first, not to the app logs.
- **End-to-end TLS:** with HTTPS to the backend, Application Gateway v2 validates the backend's certificate chain against a trusted root (a well-known CA, or a root you uploaded to the backend setting) and checks the leaf's name against the probe or backend setting host name.
- **Rotation can break three things:** the chain is incomplete (missing intermediate), the root changed (new private CA), or the name changed. Each produces a different, specific message.
- **"curl works" proves little** if curl was run with `-k` or from a machine that trusts a different set of roots.
- **Mitigate, then fix properly:** restore the old certificate if possible, or upload the new root; then put certificate rotation on a checklist with a pre-check that validates the way the gateway does.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A 502 with every backend unhealthy means Application Gateway has nowhere to send traffic. The timing points at the certificate rotation, but I'd confirm it rather than assume.

First, I'd open backend health. For TLS problems it gives a precise message, for example that the root of the backend's certificate doesn't match the trusted root on the gateway, that an intermediate certificate wasn't found, or that the common name doesn't match the probe or backend setting host name.

Then I'd look at what the backend now presents: `openssl s_client -connect backend:443 -servername <probe host> -showcerts`. I'm checking three things: is the full chain sent (leaf and intermediate), who issued it, and does the name match.

The usual causes after a rotation:
- the team installed only the leaf certificate, so the gateway can't build the chain;
- the new certificate comes from a different private CA, and the gateway's backend setting still trusts only the old root;
- the new certificate has a different name from the host name the probe uses.

'curl works' is often curl with `-k`, which skips all of this.

To mitigate fast, I'd either put the old certificate back if it's still valid, or, if the new chain is correct but from a new private root, upload that root to the backend setting. Then I'd fix the rest properly and add a pre-rotation check that validates the new certificate against the same trust store and host name the gateway uses.”

</details>

## How it works and why

**Why 502.** Application Gateway returns 502 when it can't get a valid response from the backend pool. One documented cause is unhealthy instances in the backend pool: if the health probe marks every server unhealthy, there's nothing to route to.

**How v2 validates a backend certificate** (end-to-end TLS):
- **Chain of trust.** If the backend's certificate comes from a well-known public CA, there's nothing to configure on the gateway. For a private CA, you upload the root CA certificate to the backend setting.
- **Complete chain on the server.** The backend must present the chain in order: leaf first, then intermediates, then root. Microsoft's guidance is to install the complete chain on the backend server, including the root.
- **Name check.** The common name of the leaf must match the host name in the probe or backend setting. The v2 message is: "The Common Name of the leaf certificate presented by the backend server does not match the Probe or Backend Setting hostname of the application gateway."

**Documented backend health messages** (abbreviated):

| Message | Typical cause after rotation |
| --- | --- |
| Root certificate of the server certificate doesn't match the trusted root certificate added to the application gateway | New private CA; gateway still trusts the old root |
| Intermediate certificate not found / not signed by any uploaded root | Backend sends only the leaf, or the wrong intermediate |
| Common Name doesn't match the probe or backend setting host name | Certificate issued for a different name |
| Backend certificate expired | Rotation didn't happen, or the old certificate is still served |

**Listener certificates are a separate path.** If the *front-end* certificate is in Key Vault, gateway instances poll Key Vault every four hours for a renewed version and rotate the listener automatically. Problems there show up as client-side TLS errors, not as unhealthy backends.

The diagram shows where each check happens.

```mermaid
flowchart LR
  C["Client"] -->|"HTTPS: listener cert<br/>(from Key Vault)"| AGW["Application Gateway v2"]
  AGW -->|"probe + request over TLS"| BE["Backend servers<br/>(new certificate)"]
  BE -->|"presents chain:<br/>leaf, intermediate, root"| CHK{"Gateway checks"}
  CHK -->|"chain to a trusted root?"| R1["Root in backend setting<br/>or well-known CA"]
  CHK -->|"name matches probe host?"| R2["Probe / backend<br/>setting host name"]
  CHK -->|"any check fails"| BAD["Unhealthy → 502"]
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef chk fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class C,AGW,BE edge
  class CHK chk
  class R1,R2 ok
  class BAD bad
```

## Worked example

**Reproducing the validation locally.** Application Gateway isn't available offline, but the checks it describes (chain to a trusted root, then name match) are standard X.509 validation. I built a test PKI with OpenSSL 3.0.13:
- an old root CA (what the gateway's backend setting trusts);
- a new root CA, "Example Root CA 2026", with an issuing intermediate;
- two leaf certificates from the new intermediate: one for `orders.internal.example`, one for `api.internal.example`.

Then I served each variant with `openssl s_server` and validated it as the gateway would, trusting one root and requiring the probe host name `api.internal.example`:

```bash
openssl s_client -connect 127.0.0.1:18443 -servername api.internal.example \
  -CAfile <trusted-root.crt> -verify_hostname api.internal.example -verify_return_error
```

**Real output, one stage at a time:**

```text
== 1. new leaf only, App Gateway trusts old root
   depth=0 CN = orders.internal.example
   Verify return code: 20 (unable to get local issuer certificate)
== 2. leaf + intermediate + new root, App Gateway still trusts old root
   depth=2 CN = Example Root CA 2026
   Verify return code: 19 (self-signed certificate in certificate chain)
== 3. new root uploaded to backend setting, leaf SAN is orders.internal.example
   depth=0 CN = orders.internal.example
   Verify return code: 62 (hostname mismatch)
== 4. leaf reissued for api.internal.example
   depth=2 CN = Example Root CA 2026
   depth=1 CN = Example Issuing CA 2026
   depth=0 CN = api.internal.example
   Verify return code: 0 (ok)
```

One more check: trusting the new root but serving **only the leaf** still failed with `Verify return code: 20 (unable to get local issuer certificate)`. Uploading the right root doesn't help if the server doesn't send the intermediate.

**Reading it like an incident:**
- Each stage fixes one problem and reveals the next. Real rotations often hit more than one, which is why "we fixed it and it's still broken" is common.
- Stages 1 and 2 correspond to the gateway's "intermediate not found" and "root doesn't match" messages; stage 3 to "Common Name doesn't match".
- `curl -k https://backend` would have "worked" at every stage, because `-k` skips all of these checks.

**The fix in Azure** (not run here): install the full chain on every backend server; upload `Example Root CA 2026` as a trusted root on the backend setting (keep the old root until every server has rotated); reissue or confirm the leaf for the probe's host name; then watch backend health turn healthy.

## What changes if…

**Follow-up:** “How do you make sure the next rotation doesn't cause an outage?”

<details>
<summary>Answer</summary>

- **Overlap trust before rotating.** Upload the new root to the backend setting *before* any server switches, and keep the old root until the last server has moved. A backend setting takes a list of trusted root certificates (`--root-certs` in `az network application-gateway http-settings`), so both roots can be trusted at once.
- **Pre-flight check in the pipeline.** Before installing a certificate, validate it as the gateway would: full chain present, chains to a root the gateway trusts, name matches the probe host. The `openssl` command above, run against a staging server, is enough.
- **Roll one server first.** Rotate one backend, confirm it's healthy in backend health, then the rest. Health probes will take a bad server out without taking the service down, as long as others are healthy.
- **Monitor.** Alert on the `UnhealthyHostCount` metric (Unhealthy Host Count) and on certificate expiry, so you see a problem with one server, not all of them.
- **Prefer a public CA or managed certificates where possible,** so trust changes are rare.

**Common mistake:** "fixing" it by switching the backend setting to HTTP. It restores service by removing encryption between the gateway and the backend, and it tends to stay that way.

</details>

## Practice and references

**Exercise:** Backend health shows two of four servers unhealthy with "The intermediate certificate wasn't found", and the other two healthy. Users see intermittent errors rather than a full outage. Explain why it's only partial, and write the commands you'd run to compare a healthy and an unhealthy server.

<details>
<summary>Answer key</summary>

- **Why partial:** the gateway routes only to healthy instances. The two unhealthy servers were probably rotated with only the leaf certificate, while the other two still have the old (or correctly installed) chain. Errors come from the moment each server failed probes and from reduced capacity.
- **Compare:** `openssl s_client -connect <server>:443 -servername <probe host> -showcerts` against each server; count the certificates sent (a correct server sends the leaf plus the intermediate) and compare issuers.
- **Fix:** install the intermediate on the two servers (the full chain, leaf first), then confirm backend health. Add the chain check to the rotation runbook.

</details>

**References**

- Official: [Troubleshoot backend health issues in Application Gateway](https://learn.microsoft.com/en-us/troubleshoot/azure/application-gateway/application-gateway-backend-health-troubleshooting) — Reading goal: learn each certificate-related backend health message and its fix.
- Official: [Troubleshoot bad gateway (502) errors](https://learn.microsoft.com/en-us/troubleshoot/azure/application-gateway/application-gateway-troubleshooting-502) — Reading goal: list the causes of 502, including unhealthy backends.
- Official: [TLS termination with Key Vault certificates](https://learn.microsoft.com/en-us/azure/application-gateway/key-vault-certs) — Reading goal: understand how listener certificates are polled and rotated.
- Official: [Application Gateway supported metrics](https://learn.microsoft.com/en-us/azure/azure-monitor/reference/supported-metrics/microsoft-network-applicationgateways-metrics) — Reading goal: find `UnhealthyHostCount` and the other backend metrics worth alerting on.
- Study: [OpenSSL s_client manual](https://docs.openssl.org/3.0/man1/openssl-s_client/) — Reading goal: learn `-showcerts`, `-servername`, `-CAfile` and `-verify_hostname` for checking a server's chain.

**Related:** [P-038 Kubernetes ingress 502, 503 and 504](../02-practitioner/P-038-kubernetes-ingress-502-503-504.md) · [P-043 Private endpoint DNS in hub-and-spoke](../02-practitioner/P-043-azure-private-endpoint-dns-hub-spoke.md)
