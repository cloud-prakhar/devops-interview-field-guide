# P-020 · Debug a TLS failure with `openssl s_client`

> “After a certificate renewal, browsers still load the site, but `curl`, a Java service and some mobile clients fail with ‘unable to get local issuer certificate’. Use `openssl s_client` to find the cause and prove the fix.”

**ID:** P-020 · **Band:** Practitioner · **Technology:** Linux · **Style:** Hands-on · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Security, Networking · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You connect with **`openssl s_client -connect host:443 -servername host`**, and you know why **`-servername`** (SNI, Server Name Indication) matters on shared IPs and load balancers.
- You read the **certificate chain the server sends** and the **verify return code**, and can name the common failures:
  - missing intermediate;
  - hostname mismatch;
  - expired certificate;
  - an untrusted private CA (certificate authority).
- You know **browsers can hide a missing intermediate**, while many other clients can't, so “works in my browser” proves little.
- You fix the server to send **leaf + intermediates in the right order**, and you verify with the same command.
- You add **monitoring for expiry and chain validity** from a non-browser client.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“‘Unable to get local issuer certificate’ means the client got a certificate but couldn't build a path from it to a root it trusts. After a renewal, the classic cause is that only the new leaf certificate was installed, without the intermediate CA certificate. Browsers often cope because they cache intermediates or fetch missing ones, but curl, Java and many mobile stacks don't.

I'd check from a Linux box with `openssl s_client -connect www.example.com:443 -servername www.example.com`. The `-servername` sets SNI, so a load balancer serving several sites returns the right certificate. In the output I'd look at the certificate chain section and the verify return code at the end. If the chain only shows certificate 0, whose issuer is the intermediate, and the code is 21, ‘unable to verify the first certificate’, the server isn't sending the intermediate.

Other codes point elsewhere: 62 is a hostname mismatch, so the name isn't in the subject alternative names; 10 is expired; and 20 with a correct chain means the client doesn't trust the root, which is common with private CAs.

The fix for the missing intermediate is to configure the full chain on the server, leaf first then intermediates; for nginx that's a concatenated file. Then I'd rerun `s_client` and expect code 0, and curl to succeed without extra flags. Finally, monitoring: a synthetic check from a non-browser client that validates the chain and alerts 30 days before expiry.”

</details>

## How it works and why

**What the client checks.** In a TLS (Transport Layer Security) handshake the server sends its certificate and, normally, the intermediate certificates. The client must:
1. Build a chain from the server's certificate up to a **root CA in its own trust store**. Trust comes only from that store: RFC 8446 lets a server omit the trust anchor from the chain because clients must already have it.
2. Check each certificate's signature and validity dates.
3. Check that the name it connected to matches the leaf's **subject alternative name (SAN)**.

**Why a missing intermediate breaks some clients only.** The leaf is signed by an intermediate, not the root. If the server doesn't send the intermediate, the client must already have it. Browsers often do, from a cache or by fetching it. Command-line tools, language runtimes and embedded clients usually don't. nginx's documentation describes exactly this: browsers disagreeing because of an intermediate, and the fix of concatenating the bundle after the server certificate.

**Reading `s_client`.**
- `Certificate chain` lists what the server **sent**, numbered from 0 (the leaf). With `-showcerts` it prints each certificate in PEM form. The OpenSSL manual stresses this is the list as sent, “not a verified chain”.
- `depth=` lines show the chain OpenSSL **built**, with any errors.
- `Verify return code` summarises the result.

**Common verify codes** (OpenSSL's names):

| Code | Message | Typical cause |
| --- | --- | --- |
| 0 | ok | Chain and name are valid |
| 10 | certificate has expired | `notAfter` is in the past |
| 20 | unable to get local issuer certificate | Issuer not found: missing intermediate, or root not trusted |
| 21 | unable to verify the first certificate | Only one certificate and it can't be verified, usually a missing intermediate |
| 62 | hostname mismatch | Name not in the SAN (needs `-verify_hostname` to be checked) |

**SNI.** Many servers host several certificates on one IP address and choose by the name in the ClientHello. Without `-servername`, OpenSSL (since 1.1.1) sends the host from `-connect` if it looks like a DNS name. If you connect by IP or through a tunnel, set it explicitly or you may debug the wrong certificate.

The diagram shows what the client needs to build a chain, in the broken and fixed setups. Red is the broken path, green the fixed one.

```mermaid
flowchart LR
  subgraph Broken["Server sends leaf only"]
    L1["Leaf: CN=api.test<br/>issuer: Intermediate"] -.->|"issuer not sent,<br/>not in client store"| X["verify error 20 / 21"]
  end
  subgraph Fixed["Server sends leaf + intermediate"]
    L2["Leaf: CN=api.test"] -->|"signed by"| I2["Intermediate CA"]
    I2 -->|"signed by"| R2["Root CA in client trust store"]
    R2 -->|"chain complete"| OK["Verify return code: 0 (ok)"]
  end
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef c fill:#dbeafe,stroke:#2563eb,color:#172554
  class L1,X bad
  class L2,I2,R2 c
  class OK ok
```

## Worked example

Real output from a local lab with OpenSSL 3.0.13. A private root CA signed an intermediate, which signed a leaf for `api.test`. An `openssl s_server` on `127.0.0.1:8443` served the site, and the client trusted only the root (`-CAfile root.pem`).

**Server sends only the leaf:**

```text
$ echo | openssl s_client -connect 127.0.0.1:8443 -servername api.test -CAfile root.pem -verify_hostname api.test
depth=0 CN = api.test
verify error:num=20:unable to get local issuer certificate
depth=0 CN = api.test
verify error:num=21:unable to verify the first certificate
Certificate chain
 0 s:CN = api.test
   i:CN = Example Test Intermediate CA
Verify return code: 21 (unable to verify the first certificate)

$ curl -sS --cacert root.pem --resolve api.test:8443:127.0.0.1 https://api.test:8443/
curl: (60) SSL certificate problem: unable to get local issuer certificate
```

**Server sends the leaf and the intermediate** (`s_server -cert leaf.pem -cert_chain int.pem`):

```text
depth=2 CN = Example Test Root CA
depth=1 CN = Example Test Intermediate CA
depth=0 CN = api.test
Certificate chain
 0 s:CN = api.test
   i:CN = Example Test Intermediate CA
 1 s:CN = Example Test Intermediate CA
   i:CN = Example Test Root CA
Verify return code: 0 (ok)

$ curl -sS --cacert root.pem --resolve api.test:8443:127.0.0.1 https://api.test:8443/ -o /dev/null -w "%{http_code}\n"
200
```

**Asking for a name that isn't in the certificate:**

```text
verify error:num=62:hostname mismatch
Verify return code: 62 (hostname mismatch)
curl: (60) SSL: no alternative certificate subject name matches target host name 'www.test'
```

Useful extra checks on any certificate file or live server:

```bash
openssl x509 -in leaf.pem -noout -subject -issuer -ext subjectAltName -enddate
openssl x509 -in leaf.pem -noout -checkend 2592000 && echo "valid for 30+ days"
```

The production fix for nginx is the concatenated file, server certificate first:

```bash
cat www.example.com.crt intermediate-bundle.crt > www.example.com.chained.crt
# ssl_certificate /etc/nginx/tls/www.example.com.chained.crt;
sudo nginx -t && sudo systemctl reload nginx
```

## What changes if…

**Follow-up:** “The site is behind an AWS Application Load Balancer using an ACM (AWS Certificate Manager) certificate. A partner's client still fails with code 20, and `s_client` shows a full chain. What now?”

<details>
<summary>Answer</summary>

If the server sends the full chain and verification still fails with “unable to get local issuer certificate”, the problem is on the client: it doesn't trust the root the chain ends at. Check which root the chain ends at with `-showcerts`, then check the partner's trust store: an old operating system, a Java `cacerts` file that's years out of date, or a pinned private CA bundle. Fixes are on their side: update the trust store, or add the right root. Also confirm they connect with the right name (SNI), because a load balancer with several certificates may otherwise present a different one.

**Common mistake:** telling clients to turn off verification (`curl -k`, `verify=False`) “just for now”. That removes the protection TLS exists for and rarely gets turned back on.

</details>

## Practice and references

**Exercise:** On your machine, build the lab: create a root CA, an intermediate signed by it and a leaf for `api.test` signed by the intermediate. Serve it with `openssl s_server -accept 127.0.0.1:8443 -cert leaf.pem -key leaf.key -www`, connect with `s_client` trusting only the root, then restart the server with `-cert_chain int.pem` and compare. Stop the server and delete the key files afterwards.

<details>
<summary>Answer key</summary>

With only the leaf, `s_client` lists a single certificate whose issuer is the intermediate and ends with `Verify return code: 21`, and `curl --cacert root.pem` fails with exit code 60. With `-cert_chain int.pem` the chain lists two certificates, the `depth=` lines reach depth 2 (the root), and the code is `0 (ok)`. Note that `s_server -cert` with a concatenated file loads only the first certificate, so the intermediate must be given with `-cert_chain`; web servers such as nginx instead read the whole concatenated file. Everything runs on localhost with throwaway keys.

</details>

**References**

- Official: [openssl-s_client](https://docs.openssl.org/3.0/man1/openssl-s_client/) — Reading goal: learn `-servername`, `-showcerts` and the verification options.
- Official: [X509_STORE_CTX_get_error (verify error codes)](https://docs.openssl.org/3.0/man3/X509_STORE_CTX_get_error/) — Reading goal: map codes such as 20, 21, 10 and 62 to their causes.
- Official: [openssl-x509](https://docs.openssl.org/3.0/man1/openssl-x509/) — Reading goal: print subject, issuer, SAN and dates, and use `-checkend`.
- Official: [nginx: Configuring HTTPS servers](https://nginx.org/en/docs/http/configuring_https_servers.html) — Reading goal: build a correct chained certificate file and its required order.
- Official: [RFC 8446: TLS 1.3](https://www.rfc-editor.org/rfc/rfc8446.html) — Reading goal: read how the server's Certificate message carries the chain.
- Study: [curl: SSL certificate verification](https://curl.se/docs/sslcerts.html) — Reading goal: see how curl finds its CA bundle and why `-k` is dangerous.

**Related:** [F-022 debug a URL with dig and curl](../01-foundations/F-022-debug-a-url-with-dig-and-curl.md) · [S-008 5xx after deploy behind CloudFront](../03-senior/S-008-5xx-after-deploy-behind-cloudfront.md)
