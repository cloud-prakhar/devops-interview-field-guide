# S-018 · New connections time out at peak while existing ones work

> “During the evening peak, about 2% of new connections to our API nodes time out, mostly after a one-second or three-second delay. Established connections are fine, CPU is at 40%, and the application logs show nothing. The nodes are EC2 instances running Kubernetes. Where do you look?”

**ID:** S-018 · **Band:** Senior · **Technology:** Linux · **Style:** Incident · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Networking, Reliability · **Also:** AWS, Kubernetes · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You read the symptoms: delays of about 1 s and 3 s match **SYN retransmission**, so the first SYN was dropped somewhere, and the application never saw it.
- You know three places that drop new connections while established ones flow:
  - the application's **listen (accept) queue** overflowing;
  - the kernel's **connection tracking (conntrack) table** being full;
  - on EC2, the instance's own **connection tracking allowance** being exceeded.
- You can prove each one with a counter:
  - `nstat` `ListenOverflows` and `ss -ltn` for the listen queue;
  - `nf_conntrack_count` against `nf_conntrack_max` and the kernel log for conntrack;
  - `ethtool -S` `conntrack_allowance_exceeded` for EC2.
- You fix the cause, not just the number:
  - accept faster or raise the backlog;
  - size conntrack and shorten its timeouts;
  - reduce idle tracked flows.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“One- and three-second delays are the client's SYN retransmissions. So the first SYN was dropped before the application accepted the connection. Established connections working tells me the network path is fine and the drop is about new flows. I'd check three counters on an affected node.

First, the listen queue. `ss -ltn` shows, for a listening socket, the current accept queue in Recv-Q and the backlog limit in Send-Q. `nstat -az TcpExtListenOverflows TcpExtListenDrops` counts SYNs dropped because the queue was full. If those climb at peak, the application isn't calling accept fast enough, or its backlog is too small. The backlog is capped by `net.core.somaxconn`.

Second, conntrack. Kubernetes Service routing with kube-proxy uses netfilter NAT, so every flow takes a conntrack entry. If `nf_conntrack_count` reaches `nf_conntrack_max`, the kernel tries to evict an entry that isn't yet confirmed. If it can't, it drops the packet and logs ‘nf_conntrack: table full, dropping packet’, rate-limited, in `dmesg`.

Third, on EC2, the instance tracks connections for security groups too, with its own limit per instance type. `ethtool -S eth0` shows `conntrack_allowance_exceeded`.

Then fix whichever one it is:
- For the listen queue: more accept workers, or a larger backlog.
- For kernel conntrack: raise the maximum (kube-proxy sets it from `--conntrack-max-per-core`), and shorten timeouts for idle or closing flows.
- For EC2: lower the tracked-connection idle timeout, make the security group rules symmetric so flows aren't tracked, or use a bigger instance.

Finally, I'd add all three counters to monitoring, because CPU and application logs can't see any of them.”

</details>

## How it works and why

**Why 1 s and 3 s.** When a SYN gets no answer, the client retransmits it with exponential backoff. RFC 6298 sets the initial retransmission timeout to 1 second, and Linux retries up to `tcp_syn_retries` times (default 6), so successful retries land at about 1 s, 3 s, 7 s after the first attempt. A spike of connection times at those values means SYNs or SYN-ACKs are being lost.

**The listen queue.** `listen(fd, backlog)` sets the maximum length of the queue of established connections waiting for `accept()`. Since Linux 2.2, incomplete connections (still in the handshake) have their own queue, sized by `net.ipv4.tcp_max_syn_backlog`, which is ignored when SYN cookies are on. The backlog is silently capped at `net.core.somaxconn`, which defaults to 4096 since Linux 5.4 (128 before). When the accept queue is full, Linux drops the handshake packet and the client retries. (With `tcp_abort_on_overflow`, disabled by default, it would send a reset instead.) The application sees nothing, because the connection never reached it. Causes are usually an event loop blocked by slow work, too few accept threads, or a small backlog set in the code or framework.

**Conntrack.** Netfilter tracks every flow that passes through stateful rules or NAT. Kubernetes Services implemented by kube-proxy in iptables or nftables mode use NAT, so every connection to a Service takes an entry. Key knobs:
- `nf_conntrack_max`: the maximum number of entries. It defaults to the hash table size, which is calculated from memory.
- `nf_conntrack_count`: entries currently allocated.
- `nf_conntrack_tcp_timeout_established`: how long an idle established flow is kept. The default is 432000 seconds, five days, so leaked idle connections pile up.

When a new flow arrives and the count is above the maximum, the kernel first tries to drop an unconfirmed (“early drop”) entry. If none can be dropped, it drops the packet and logs a rate-limited `nf_conntrack: table full, dropping packet` warning (with the netns number for other network namespaces). kube-proxy sets the maximum from `--conntrack-max-per-core` (default 32768) times cores, with a floor of `--conntrack-min` (default 131072).

**EC2 connection tracking.** Separately from the kernel, EC2 tracks connections for security groups. Each instance type has a tracking allowance. Packets dropped because it's exceeded show in the ENA driver statistic `conntrack_allowance_exceeded`. `conntrack_allowance_available` shows how many more can be tracked (ENA driver 2.8.1 or later). Flows aren't tracked when security group rules allow all traffic in both directions (`0.0.0.0/0` or `::/0` inbound and outbound), so symmetric open rules on, say, a public load-balanced port reduce tracking. You can also set a lower TCP established idle timeout for tracking; the default is 432000 seconds on most instance types and 350 seconds on Nitro v6.

The diagram follows a SYN through the three places it can be dropped. Red marks drop points, green is success.

```mermaid
flowchart LR
  C["Client SYN"] -->|"arrives at ENI"| E{"EC2 tracking<br/>allowance left?"}
  E -->|"no: conntrack_allowance_exceeded"| X1["Dropped"]
  E -->|"yes"| K{"Kernel conntrack<br/>count < max?"}
  K -->|"no, and no early drop:<br/>table full"| X2["Dropped"]
  K -->|"yes: NAT to pod"| L{"Accept queue<br/>below backlog?"}
  L -->|"no: ListenOverflows"| X3["Dropped"]
  L -->|"yes"| A["accept() in app"]
  classDef drop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef check fill:#dbeafe,stroke:#2563eb,color:#172554
  class X1,X2,X3 drop
  class A,C ok
  class E,K,L check
```

## Worked example

A real local test of listen-queue overflow (Docker container, Linux 6.6 WSL2 kernel). A Python server calls `listen(4)` and never accepts; a client tries 20 connections with a 1.5-second timeout.

```text
before: TcpExtListenOverflows=0 TcpExtListenDrops=0
connect ok=5 timed out=15
State  Recv-Q Send-Q Local Address:Port Peer Address:Port
LISTEN 5      4          127.0.0.1:8080      0.0.0.0:*
after: TcpExtListenOverflows=30 TcpExtListenDrops=30
somaxconn: 4096 tcp_max_syn_backlog: 1024 syncookies: 1
```

Five connections completed (the queue holds backlog + 1 here), then 15 timed out. The counters went up by 30, not 15: each client retransmitted its SYN within the 1.5-second timeout, and each retransmission was dropped and counted too. `ss` shows Recv-Q 5 against Send-Q 4: the queue is full.

Checks on a real node, with illustrative output:

```text
$ sysctl net.netfilter.nf_conntrack_count net.netfilter.nf_conntrack_max
net.netfilter.nf_conntrack_count = 262139
net.netfilter.nf_conntrack_max = 262144
$ dmesg -T | grep -c 'nf_conntrack: table full'
418
$ ethtool -S eth0 | grep conntrack
     conntrack_allowance_exceeded: 0
     conntrack_allowance_available: 136812
```

Here the kernel table is full and EC2's allowance is fine. A quick look at what fills the table is `conntrack -L -p tcp | awk '{print $4}' | sort | uniq -c`, which counts TCP entries by state using conntrack-tools; check the column on your version. Thousands of idle `ESTABLISHED` entries suggest clients leaking connections, which the five-day default keeps for a long time.

## What changes if…

**Follow-up:** “You raise `nf_conntrack_max` fourfold and the drops stop. A week later they're back. What did you miss?”

<details>
<summary>Answer</summary>

You treated the limit, not the growth. Something creates or keeps flows faster than they expire. Common causes:
- clients that open a new connection per request instead of reusing them;
- connections that are abandoned without a FIN, which stay tracked for five days with the default established timeout;
- a burst of short UDP flows such as DNS.

Look at the table by state and by destination, fix connection reuse in the clients, and lower the timeouts to match your real idle times (for example, `nf_conntrack_tcp_timeout_established` to a few hours, above your longest legitimate idle connection). Also check that kube-proxy or another agent doesn't reset the sysctl you changed, since kube-proxy sets the maximum on start.

**Common mistake:** raising the limit without checking memory and hash table size. Each entry uses kernel memory, and a table much larger than its hash buckets makes lookups slower. Size `nf_conntrack_buckets` with it.

</details>

## Practice and references

**Exercise:** In a container, start a TCP server with a backlog of 4 that never calls `accept()`. Open 20 connections with a short timeout. Record `ss -ltn` and `nstat -az TcpExtListenOverflows` before and after, and explain the numbers.

<details>
<summary>Answer key</summary>

You'll see about backlog + 1 connections succeed. The rest time out, and Recv-Q sits at the backlog + 1 while Send-Q shows the backlog. `TcpExtListenOverflows` grows by more than the number of failed clients, because each SYN retransmission is dropped and counted again. Raising the backlog in the code moves the point of failure but doesn't fix a server that doesn't accept. Calling `accept()` in a loop makes the counters stop growing. The test is local and free; the container removes itself with `--rm`. `nstat` and `ss` come from the `iproute2` package.

</details>

**References**

- Official: [tcp(7)](https://man7.org/linux/man-pages/man7/tcp.7.html) — Reading goal: read `tcp_syn_retries`, `tcp_abort_on_overflow` and `tcp_max_syn_backlog`.
- Official: [listen(2)](https://man7.org/linux/man-pages/man2/listen.2.html) — Reading goal: learn the backlog, the two queues and the `somaxconn` cap.
- Official: [Netfilter conntrack sysctl variables](https://docs.kernel.org/networking/nf_conntrack-sysctl.html) — Reading goal: understand `nf_conntrack_max`, `nf_conntrack_count`, buckets and timeouts.
- Official: [kube-proxy command-line reference](https://kubernetes.io/docs/reference/command-line-tools-reference/kube-proxy/) — Reading goal: see how kube-proxy sizes the conntrack table.
- Official: [Amazon EC2 security group connection tracking](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-connection-tracking.html) — Reading goal: learn which flows are tracked and how to tune timeouts.
- Official: [Monitor network performance for ENA settings](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/monitoring-network-performance-ena.html) — Reading goal: read `conntrack_allowance_exceeded` and related counters.
- Study: [conntrack(8) from conntrack-tools](https://conntrack-tools.netfilter.org/conntrack.html) — Reading goal: list and count tracked flows.

**Related:** [P-021 TCP states, ss and TIME_WAIT](../02-practitioner/P-021-tcp-states-ss-and-time-wait.md) · [P-019 too many open files](../02-practitioner/P-019-too-many-open-files.md)
