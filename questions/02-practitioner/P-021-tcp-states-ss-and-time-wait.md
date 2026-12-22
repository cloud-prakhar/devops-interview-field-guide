# P-021 · TCP states, `ss`, and the truth about TIME_WAIT

> “A service that calls an internal API thousands of times a second starts failing with ‘Cannot assign requested address’. `ss` shows 28,000 sockets in TIME_WAIT. A colleague wants to turn on every TIME_WAIT kernel tweak they can find. Explain what TIME_WAIT is and what you'd actually do.”

**ID:** P-021 · **Band:** Practitioner · **Technology:** Linux · **Style:** Concept · **Roles:** SRE, DevOps · **Domains:** Networking, Performance · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You can walk through the main **TCP states**: LISTEN, ESTABLISHED, FIN-WAIT, CLOSE-WAIT, LAST-ACK, TIME-WAIT. You know **which side** ends up in each.
- You know **TIME_WAIT is normal and useful**: it's held by the side that **closes first**, for twice the maximum segment lifetime (60 seconds on Linux). It stops old packets from confusing a new connection with the same addresses and ports.
- You can explain **ephemeral port exhaustion**: one client IP to one server IP and port can only open about 28,000 new connections per minute with Linux's default port range, which gives `EADDRNOTAVAIL`.
- You prefer **connection reuse** (keep-alive, pooling) over kernel tweaks, and you know what `tcp_tw_reuse` does and why the kernel says not to change it casually.
- You use **`ss`** with state filters to count and inspect sockets.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“When a TCP connection closes, the side that sends the first FIN goes through FIN-WAIT and ends in TIME_WAIT. The other side goes through CLOSE-WAIT and LAST-ACK. TIME_WAIT lasts two maximum segment lifetimes, 60 seconds on Linux. It exists so a delayed packet from the old connection can't be mistaken for part of a new connection using the same four values: source IP, source port, destination IP, destination port. It also lets the closer resend the final ACK if it was lost.

The error here, ‘Cannot assign requested address’, is `EADDRNOTAVAIL` from `connect()`: no free ephemeral port. Linux picks client ports from 32768 to 60999 by default, about 28,000 ports. If this service opens a new connection per request to the same API address and closes it first, each closed connection keeps its port tied up in TIME_WAIT for a minute. So it can sustain only about 470 new connections a second to that one destination before it runs out. 28,000 TIME_WAIT sockets is exactly that.

The real fix is to stop creating a connection per request: use HTTP keep-alive and a connection pool, so a few hundred long-lived connections carry thousands of requests. If that's not possible right away, more destination addresses or more source IPs widen the space, and widening the port range helps a bit.

`tcp_tw_reuse` lets new outgoing connections reuse a TIME_WAIT port when it's safe, using TCP timestamps. The kernel documentation says it ‘should not be changed without advice/request of technical experts’, and its default already allows it for loopback. I'd fix the connection churn rather than tune the kernel around it.”

</details>

## How it works and why

**The states you'll see in `ss`.**

| State | Meaning | Which side |
| --- | --- | --- |
| LISTEN | Waiting for connections | Server |
| SYN-SENT / SYN-RECV | Handshake in progress | Client / server |
| ESTABLISHED | Open and carrying data | Both |
| FIN-WAIT-1, FIN-WAIT-2 | We sent FIN, waiting for the peer's ACK and FIN | The side that closed first |
| CLOSE-WAIT | Peer sent FIN; **our application hasn't closed yet** | The side that closes second |
| LAST-ACK | We sent our FIN after CLOSE-WAIT, waiting for the final ACK | The side that closes second |
| TIME-WAIT | Connection done; holding the four-tuple for 2 × MSL | The side that closed first |

RFC 9293 shows the normal close: the first closer goes FIN-WAIT-1 → FIN-WAIT-2 → TIME-WAIT → (after 2 MSL) CLOSED.

**Why TIME_WAIT matters.** It protects new connections from old duplicate segments, and lets the closer retransmit the final ACK. Linux holds it for a fixed 60 seconds (`TCP_TIMEWAIT_LEN` in the kernel source). Note that `tcp_fin_timeout` is a different setting: it controls how long an orphaned connection stays in FIN-WAIT-2, not TIME_WAIT. Sockets in TIME_WAIT are small “minisockets” (`ss` groups them with SYN-RECV as `bucket` states), so thousands of them are cheap. They're a problem only when they exhaust ports.

**Ephemeral port exhaustion.**
- A connection is identified by its four-tuple. TIME_WAIT blocks reuse of that **exact** tuple.
- From one client IP to one server IP and port, the only thing that varies is the client's source port. The default range is 32768 to 60999 (28,232 ports, per the kernel's `ip_local_port_range` documentation).
- With each port held for 60 seconds after close, the ceiling is about 28,232 ÷ 60 ≈ **470 new connections per second** to that destination, per source IP.
- When no port is free, `connect()` fails with `EADDRNOTAVAIL`, which most languages show as “Cannot assign requested address”.

**The fixes, in order.**
1. **Reuse connections.** HTTP keep-alive and a bounded pool turn thousands of short connections into a few long ones. This also saves handshakes and TLS setup.
2. **Close on the right side.** If the server closes first, TIME_WAIT lands on the server, which has one fixed port and many client tuples, so it rarely runs out.
3. **Widen the tuple space.** More destination addresses (several backend IPs) or source IPs.
4. **Kernel settings, carefully.** `tcp_tw_reuse` (0 off, 1 on, 2 loopback only, default 2) allows safe reuse for outgoing connections. Widening `ip_local_port_range` gives a little more room. Ignore old advice to use `tcp_tw_recycle`: it isn't in the current kernel documentation because it was removed.

**CLOSE-WAIT is different.** Many CLOSE-WAIT sockets mean your application isn't closing connections the peer has closed: a leak in your code, not a kernel setting (see [P-019](P-019-too-many-open-files.md)).

The diagram shows the close sequence and where each state appears. Blue is the client, which closes first here; purple is the server.

```mermaid
sequenceDiagram
  autonumber
  box rgb(219, 234, 254) Client (closes first)
    participant C as Client socket
  end
  box rgb(237, 233, 254) Server
    participant S as Server socket
  end
  Note over C,S: ESTABLISHED on both sides
  C->>S: FIN (client enters FIN-WAIT-1)
  S-->>C: ACK (client FIN-WAIT-2, server CLOSE-WAIT)
  Note over S: Server app must call close()
  S->>C: FIN (server LAST-ACK)
  C-->>S: ACK (server CLOSED)
  Note over C: Client TIME-WAIT for 60 s,<br/>then CLOSED and port free
```

## Worked example

Real output from a local test. A Python server on `127.0.0.1:18080` replies and **closes first**; a client opens and closes 500 connections in a loop.

```text
$ ss -tan state time-wait '( sport = :18080 )' | head -3
Recv-Q Send-Q Local Address:Port  Peer Address:Port Process
0      0          127.0.0.1:18080    127.0.0.1:57984
0      0          127.0.0.1:18080    127.0.0.1:59754

$ ss -s | head -3
Total: 359
TCP:   543 (estab 10, closed 520, orphaned 0, timewait 520)

$ cat /proc/sys/net/ipv4/ip_local_port_range /proc/sys/net/ipv4/tcp_tw_reuse
32768	60999
2
```

Because the server closed first, the TIME_WAIT sockets are on the server side (local port 18080), and the client's ephemeral ports were freed immediately.

The production case (illustrative numbers): a worker calls `http://10.0.5.20:8080` about 600 times a second, a new connection each time, and the client closes first.
- Ceiling: 28,232 ports ÷ 60 s ≈ 470 connections per second. At 600 per second, ports run out within about a minute.
- `ss -tan state time-wait '( dport = :8080 )' | wc -l` shows about 28,000.

The fix was to switch the HTTP client to a shared session with keep-alive and a pool of 50 connections. TIME_WAIT dropped to a few dozen, and p99 latency fell, because most requests no longer paid for a TCP handshake.

```python
import requests
from requests.adapters import HTTPAdapter

session = requests.Session()                      # reuse one session for the whole process
session.mount("http://", HTTPAdapter(pool_connections=1, pool_maxsize=50))

def call_api(payload):
    r = session.post("http://10.0.5.20:8080/v1/score", json=payload, timeout=2)
    r.raise_for_status()
    return r.json()
```

## What changes if…

**Follow-up:** “Requests go through a NAT gateway to a third-party API on one IP and port. You see connection failures at peak even though your hosts have free ports. Why?”

<details>
<summary>Answer</summary>

The NAT gateway translates your traffic to its own public IP and source ports. To a single destination IP and port, the gateway has a limited number of source ports per public IP, and every new connection from every host behind it shares that space. At peak you can exhaust the NAT's ports for that destination even when each host is fine. On AWS, the NAT gateway's `ErrorPortAllocation` metric counts times it “could not allocate a source port”. AWS's troubleshooting guide says each IPv4 address on a NAT gateway “can support up to 55,000 concurrent connections”. Fixes:
- reuse connections (keep-alive, pooling) so fewer new connections are needed;
- add secondary IP addresses to the NAT gateway, or spread traffic over more gateways;
- use several destination addresses if the provider offers them.

**Common mistake:** setting `tcp_tw_reuse=1` on the application hosts. Their ports were never the limit; the NAT's translations were.

</details>

## Practice and references

**Exercise:** Run a tiny local server and client (in any language) that opens and closes 500 connections. First let the **client** close first, then change the server to close first. Each time, run `ss -tan state time-wait` and note which side holds the TIME_WAIT sockets and which port appears as local.

<details>
<summary>Answer key</summary>

When the client closes first, TIME_WAIT sockets appear with the client's ephemeral ports as the local port and `:18080` (or your server port) as the peer, so they consume the client's port range. When the server closes first, they appear with the server's port as local, and the client's ephemeral ports are free at once. They disappear about 60 seconds later either way. Everything runs on localhost; stop the server when done.

</details>

**References**

- Official: [RFC 9293: Transmission Control Protocol](https://www.rfc-editor.org/rfc/rfc9293.html) — Reading goal: follow the state diagram and the normal and simultaneous close sequences.
- Official: [IP Sysctl (kernel documentation)](https://docs.kernel.org/networking/ip-sysctl.html) — Reading goal: read `ip_local_port_range`, `tcp_tw_reuse`, `tcp_fin_timeout` and `tcp_max_tw_buckets`.
- Official: [ss(8) — Linux manual page](https://man7.org/linux/man-pages/man8/ss.8.html) — Reading goal: filter by state and by port expressions.
- Official: [connect(2) — Linux manual page](https://man7.org/linux/man-pages/man2/connect.2.html) — Reading goal: see when `EADDRNOTAVAIL` is returned.
- Official: [NAT gateway metrics and dimensions](https://docs.aws.amazon.com/vpc/latest/userguide/metrics-dimensions-nat-gateway.html) — Reading goal: find `ErrorPortAllocation` and what it means.
- Official: [Troubleshoot NAT gateways](https://docs.aws.amazon.com/vpc/latest/userguide/nat-gateway-troubleshooting.html) — Reading goal: see the 55,000 connections per IP address limit and the secondary IP fix.
- Study: [Requests: Session objects](https://requests.readthedocs.io/en/latest/user/advanced/#session-objects) — Reading goal: reuse connections with a session.

**Related:** [P-019 too many open files](P-019-too-many-open-files.md) · [P-004 NAT gateway versus VPC endpoints](P-004-nat-gateway-versus-vpc-endpoints.md)
