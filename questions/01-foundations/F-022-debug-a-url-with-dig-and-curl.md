# F-022 · Debug “the site doesn't work” with dig and curl

> “Someone says `https://api.internal.example` doesn't work from a server. Using only `dig`, `getent` and `curl`, show me how you find out whether it's DNS, the network, TLS or the application.”

**ID:** F-022 · **Band:** Foundations · **Technology:** Linux · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Networking, Performance · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You test **layer by layer**: name resolution, then TCP connection, then TLS (Transport Layer Security), then the HTTP response.
- You know **`dig` asks DNS directly**, while applications resolve names through the system resolver (which reads `/etc/hosts` and `nsswitch.conf`). `getent hosts` shows what the application sees.
- You read the **DNS status**: NOERROR with an answer, NXDOMAIN (name doesn't exist) or SERVFAIL (the resolver couldn't get an answer).
- You use **`curl -v`** to see each step, and **curl's exit codes** (6, 7, 28, 35, 60) to name the failing layer.
- You use **`--resolve`** to test a specific server without changing DNS, and **`-w`** timings to see where time goes.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd go one layer at a time. First names: `dig api.internal.example` shows the status and the answer from the resolver in `/etc/resolv.conf`. NXDOMAIN means the name doesn't exist there, which is often a private zone not visible from this network. SERVFAIL means the resolver failed, for example because the upstream server didn't respond. Then `getent hosts api.internal.example`, because the application uses the system resolver, and a stale `/etc/hosts` entry can give a different answer from `dig`.

Then the connection: `curl -v https://api.internal.example/health`. The verbose output shows the IP it tries, whether TCP connects, the TLS handshake and certificate, then the request and response. Curl's exit code names the layer: 6 couldn't resolve, 7 connection refused or failed, 28 timeout (usually a firewall or security group dropping packets), 35 TLS handshake failed, 60 certificate couldn't be verified. If I get an HTTP status, the network is fine and it's the application or a proxy.

To test one backend directly, I'd use `--resolve` to point the name at a specific IP, which keeps the right Host header and TLS name. And `-w` with `time_namelookup`, `time_connect`, `time_appconnect` and `time_starttransfer` shows whether slowness is DNS, network, TLS or the server.”

</details>

## How it works and why

**What happens when a program opens a URL.**
1. **Resolve the name.** The program calls the C library's `getaddrinfo()`. That follows `hosts:` in `/etc/nsswitch.conf`, usually `/etc/hosts` first, then DNS servers from `/etc/resolv.conf`.
2. **Open a TCP connection** to the address and port.
3. **TLS handshake** for HTTPS. The client sends the hostname (SNI, Server Name Indication), and checks that the server's certificate is valid and matches that name.
4. **Send the HTTP request** and read the response.

**`dig` versus `getent`.** `dig` is a DNS tool. The BIND manual says it “tries each of the servers listed in `/etc/resolv.conf`” unless you name a server with `@`. It doesn't read `/etc/hosts`. `getent hosts <name>` goes through the same library path as applications. When they disagree, the application follows `getent`.

**Reading `dig`.**
- `status: NOERROR` with an ANSWER section means the name resolved.
- `NXDOMAIN` means the name doesn't exist.
- `SERVFAIL` means the resolver couldn't get an answer.
- The number after the name is the remaining TTL (time to live) in seconds: how long caches may keep the answer. That matters right after a DNS change.
- `dig @<server> name` compares resolvers; `+short` prints only the answer; `+trace` follows the delegation from the root.

**Reading curl.** `curl -v` prints lines starting `*` (curl's own steps), `>` (request headers sent) and `<` (response headers received). The curl manual lists exit codes:

| Exit code | Meaning | Usual layer |
| --- | --- | --- |
| 6 | Could not resolve host | DNS |
| 7 | Failed to connect to host | Nothing listening (refused) or no route |
| 28 | Operation timeout | Packets dropped: firewall, security group, routing |
| 35 | TLS/SSL connect error | Handshake failed, for example protocol or SNI problems |
| 60 | Peer certificate cannot be authenticated | Expired, self-signed or wrong-name certificate |

A **refused** connection gets an immediate answer from the other host. A **timeout** usually means something silently dropped the packets.

**Testing one server.** `--resolve host:port:addr` makes curl use that address for that host and port, while still sending the right Host header and SNI. That's how you test a single backend or a new load balancer before switching DNS.

The diagram maps each layer to the tool and to the curl exit code when it fails.

```mermaid
flowchart LR
  N["1 Name<br/>dig, getent hosts"] -->|"address found"| T["2 TCP connect<br/>curl -v: Connected to"]
  T -->|"connected"| S["3 TLS handshake<br/>curl -v: certificate lines"]
  S -->|"verified"| H["4 HTTP<br/>&lt; HTTP/2 200"]
  N -.->|"fails: exit 6<br/>NXDOMAIN or SERVFAIL"| E["Stop and fix<br/>this layer"]
  T -.->|"fails: exit 7 refused<br/>exit 28 timeout"| E
  S -.->|"fails: exit 35 or 60"| E
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class N,T,S step
  class H ok
  class E bad
```

## Worked example

Real output from a Linux machine (curl 8 with OpenSSL 3, `dig` from BIND 9), using public names so you can repeat it. The IP addresses will differ for you.

```text
$ dig example.com A +noall +comments +answer
;; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 30278
;; flags: qr rd ra; QUERY: 1, ANSWER: 2, AUTHORITY: 0, ADDITIONAL: 1
;; ANSWER SECTION:
example.com.		103	IN	A	172.66.147.243
example.com.		103	IN	A	104.20.23.154

$ dig foo.invalid +noall +comments | grep status
;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 29489

$ curl -sv -o /dev/null https://example.com      # selected lines
* Host example.com:443 was resolved.
*   Trying 172.66.147.243:443...
* Connected to example.com (172.66.147.243) port 443
* SSL connection using TLSv1.3 / TLS_AES_256_GCM_SHA384 / X25519 / id-ecPublicKey
> GET / HTTP/2
> Host: example.com
< HTTP/2 200
```

Each failing layer, with its exit code:

```text
$ curl -sS -o /dev/null https://nonexistent.invalid
curl: (6) Could not resolve host: nonexistent.invalid
$ curl -sS -o /dev/null http://127.0.0.1:9
curl: (7) Failed to connect to 127.0.0.1 port 9 after 0 ms: Couldn't connect to server
$ curl -sS -o /dev/null --connect-timeout 3 http://10.255.255.1
curl: (28) Failed to connect to 10.255.255.1 port 80 after 3000 ms: Timeout was reached
```

Where the time goes (seconds, measured from the start of the request):

```text
$ curl -sS -o /dev/null -w 'dns=%{time_namelookup} connect=%{time_connect} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total} code=%{http_code}\n' https://example.com
dns=0.053127 connect=0.102777 tls=0.155226 ttfb=0.213810 total=0.213940 code=200
```

Testing one backend before a DNS change (the address and name are placeholders):

```bash
curl -v --resolve api.internal.example:443:10.0.12.34 https://api.internal.example/health
```

## What changes if…

**Follow-up:** “`dig` returns the right address, but the application still connects to the old server. What could cause that?”

<details>
<summary>Answer</summary>

Something between the application and DNS is answering differently. Check `getent hosts <name>`: an `/etc/hosts` entry wins over DNS on most systems. Check for caches: a local caching resolver, or the application's own runtime; for example, some language runtimes cache DNS answers for the life of the process, so the app keeps the old address until it restarts. Also look at the TTL: right after a change, other resolvers may serve the old record until it expires. And confirm the application uses the same name, not a different hostname from its config.

**Common mistake:** testing only with `dig` and declaring DNS fine. `dig` bypasses `/etc/hosts` and the application's caches, so it can't prove what the application resolves.

</details>

## Practice and references

**Exercise:** On your machine, run `dig example.com`, `dig foo.invalid` and `getent hosts localhost`. Then produce curl exit codes 6, 7 and 28 on purpose, and run the `-w` timing command three times. Explain each result and which layer it points at.

<details>
<summary>Answer key</summary>

`dig example.com` returns NOERROR with A records and a TTL. `dig foo.invalid` returns NXDOMAIN because `.invalid` is reserved and never resolves. `getent hosts localhost` returns an entry from `/etc/hosts`, which `dig` wouldn't use. Exit 6 comes from an unresolvable name, exit 7 from a closed local port such as `127.0.0.1:9`, and exit 28 from an unroutable address with `--connect-timeout 3`. The timings usually vary a little between runs; the first run may have a longer `dns=` value if the resolver's cache was cold. Only ordinary DNS and HTTPS requests are made.

</details>

**References**

- Official: [BIND 9 manual pages: dig](https://bind9.readthedocs.io/en/latest/manpages.html) — Reading goal: learn `@server`, `+short`, `+trace` and how dig chooses a resolver.
- Official: [curl man page](https://curl.se/docs/manpage.html) — Reading goal: read `-v`, `--resolve`, `-w` variables and the exit code list.
- Official: [getent(1) — Linux manual page](https://man7.org/linux/man-pages/man1/getent.1.html) — Reading goal: see how `getent hosts` uses the system resolver.
- Official: [nsswitch.conf(5) — Linux manual page](https://man7.org/linux/man-pages/man5/nsswitch.conf.5.html) — Reading goal: understand the order of `files` and `dns` for host lookups.
- Official: [hosts(5) — Linux manual page](https://man7.org/linux/man-pages/man5/hosts.5.html) — Reading goal: know the format of `/etc/hosts` and why it overrides DNS.
- Official: [RFC 6761: Special-Use Domain Names](https://www.rfc-editor.org/rfc/rfc6761.html) — Reading goal: see why names under `.invalid` are safe for failure tests.
- Study: [Everything curl](https://everything.curl.dev/) — Reading goal: read the sections on verbose output and name resolution.

**Related:** [F-005 web server unreachable on EC2](F-005-web-server-unreachable-on-ec2.md) · [F-008 read an unhealthy target reason](F-008-read-an-unhealthy-target-reason.md)
