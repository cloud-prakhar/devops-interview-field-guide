# S-053 · Health checks pass, but the proxy returns 502 and large uploads hang

> “Two complaints after we moved a service to a new Docker host. One: every time we redeploy the API container, the nginx container in front returns 502 until someone restarts it. Two: small requests to a partner over our VPN work, but uploads above a few kilobytes hang until they time out. The network team says the network is fine. Work through both.”

**ID:** S-053 · **Band:** Senior · **Technology:** Docker · **Style:** Incident · **Roles:** SRE, Cloud Platform, DevOps · **Domains:** Networking, Reliability · **Verified:** 2026-12-24

[← Senior index](README.md)

## What I’m listening for

- **Two separate problems.** You don't force them into one theory because they arrived together.
- **You test layer by layer** from inside the right network namespace: name, address, port, then packet size.
- **Stale name resolution:** the name is correct *now*, but the client looked it up once and kept the old address.
- **Packet size:** “small works, large hangs” suggests a maximum transmission unit (MTU) problem with the “too big” messages blocked.
- **You fix the cause and prove it,** instead of scheduling restarts.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd treat these as two incidents.

For the 502, the pattern is the clue: redeploying the API breaks it, and restarting nginx fixes it. A recreated container gets a new IP address. Docker's DNS server gives the new one immediately. But open-source nginx resolves a fixed name in `proxy_pass` when it loads its configuration and keeps that address. To confirm, I'd compare what the nginx container resolves now with the upstream address in its error log. If they differ, that's it. To restore service, `nginx -s reload` is enough, without a restart. For the permanent fix, I'd make nginx resolve at run time, using Docker's DNS server as its resolver and a variable in `proxy_pass`, or have the deployment reload the proxy.

For the uploads: small works, large hangs, and only over the VPN. A VPN adds headers, so its packets must be smaller, maybe 1400 bytes instead of 1500. Containers on a Docker bridge usually use 1500. Normally, a router sends back an ICMP message saying ‘too big’, and the sender adapts. If a firewall drops those messages, the sender keeps resending packets that never arrive.

I'd prove it with pings of increasing size with fragmentation forbidden, from inside the container's network. If 1372 bytes gets through and 1373 doesn't, the path takes 1400. Then I'd set the MTU on that Docker network to match, and ask the network team to allow the ICMP message, because that's the real defect.

The network team can be right that the link is fine. It's the combination that fails.”

</details>

## How it works and why

**How names work in Docker.**

| Network | DNS server in the container | Container names |
| --- | --- | --- |
| User-defined | `127.0.0.11`, Docker's own | Resolved; other names are forwarded to the host's servers |
| Default bridge | Copied from the host | Not resolved |

So one failing lookup has two different meanings. If container names work but external names fail, the *forwarding* is broken: look at the host's servers or the `--dns` option. If container names fail too, check that both containers share a user-defined network.

**Why the answer goes stale.** DNS is only asked when a client asks. Clients that resolve once and keep the result (nginx with a fixed name, connection pools, some language runtimes) keep using an address that no longer exists. Or worse, an address that now belongs to *another* container.

**Why only large transfers hang.**

1. Both sides agree on a segment size based on their own interfaces, for example 1460 bytes for an MTU of 1500. The smaller link in the middle isn't visible to them.
2. The connection opens and small requests fit, so health checks pass.
3. A full-size packet reaches the smaller link. It's marked “don't fragment”, so the router drops it and sends an ICMP “fragmentation needed” message.
4. If a firewall drops that message, the sender never learns. This is called a path MTU black hole.

Follow the red path in the diagram: the packet is dropped, and so is the message that would have explained why.

```mermaid
sequenceDiagram
  box rgb(219,234,254) Docker host
  participant C as Container (MTU 1500)
  end
  box rgb(254,243,199) Path
  participant R as VPN gateway (MTU 1400)
  participant F as Firewall rule
  end
  box rgb(220,252,231) Partner
  participant S as Server
  end
  C->>S: TCP handshake, small packets
  S-->>C: works, health check is green
  rect rgb(254,226,226)
  C->>R: 1500-byte packet, don't fragment
  R--xS: too big, dropped
  R->>F: ICMP: fragmentation needed, use 1400
  F--xC: ICMP blocked
  C->>R: sends the same packet again, until timeout
  end
  rect rgb(220,252,231)
  Note over C,S: Fix: set the network's MTU to 1400
  C->>S: 1400-byte packets fit
  end
```

**A third cause to keep in mind: overlapping addresses.** Docker picks private ranges for its networks. If one matches your office or VPN range, the host sends that traffic into the bridge instead of the VPN, so some destinations are unreachable from this host only. Check with `docker network inspect` and `ip route`, and set `default-address-pools` in the daemon configuration to a range that your network team reserves for it.

## Worked example

Both problems reproduced on Docker Engine 29.1.3, all in local containers.

**Problem 1.** Two nginx proxies in front of the same API: port 18153 has a fixed `proxy_pass http://api53:8000;`. Port 18154 resolves at run time:

```nginx
resolver 127.0.0.11 valid=5s;
location / {
  set $up http://api53:8000;
  proxy_pass $up;
}
```

I recreated the API so that it got a new address:

```text
before: api53 = 172.18.0.2     port 18153: 200   port 18154: 200
after:  api53 = 172.18.0.5     port 18153: 502   port 18154: 200

$ docker exec px53 getent hosts api53
172.18.0.5        api53  api53
$ docker logs px53 | tail -1
[error] connect() failed (111: Connection refused) while connecting to upstream, … upstream: "http://172.18.0.2:8000/"
$ docker exec px53 nginx -s reload
after reload:                  port 18153: 200   port 18154: 200
```

DNS gave `.5`, while nginx was still calling `.2`. With a variable in `proxy_pass`, the rules for passing the path are different, so test your routes after the change. If you use an `upstream` block, nginx 1.27.3 and later also offer the `resolve` parameter on `server`.

**Problem 2.** A router container with a 1400-byte link stands in for the VPN. I uploaded 200 KB through it:

```text
ICMP allowed:   200 KB upload -> 200
ICMP blocked:   small POST    -> 200
                200 KB upload -> curl: (28) Operation timed out after 6001 milliseconds
```

**Find the exact limit.** The size excludes 28 bytes of headers:

```text
$ ping -c 2 -M do -s 1372 172.20.0.2     # 1372 + 28 = 1400
2 packets transmitted, 2 received, 0% packet loss
$ ping -c 2 -M do -s 1373 172.20.0.2     # 1401
2 packets transmitted, 0 received, 100% packet loss
```

**Fix the client's network, with ICMP still blocked:**

```text
$ docker network create -o com.docker.network.driver.mtu=1400 partner
200 KB upload -> 200
```

**Tools without changing the image.** Slim containers have no `ping` or `dig`. Join their network from a tools container:

```bash
docker run --rm -it --network container:orders-api <your-tools-image> \
  sh -c 'cat /etc/resolv.conf; ip route; ping -c 2 -M do -s 1372 partner.example.com'
```

## What changes if…

**Follow-up:** “A new symptom, on another host: container names resolve instantly, but every call to an external API takes exactly 5 seconds longer than it should. Where do you look?”

<details>
<summary>Worked answer</summary>

Container names are answered by Docker's own DNS server. External names are forwarded to upstream servers, so this points to an upstream one that doesn't answer. Five seconds is a common resolver timeout, after which the next server is tried.

I reproduced the extreme case with a dead upstream (`--dns 192.0.2.53`): `nslookup example.com` failed after 5.00 seconds, while the container name still resolved.

Check:
1. `cat /etc/resolv.conf` in the container. On a user-defined network, the comment `ExtServers` shows which servers are used.
2. Query each of them directly from the container's network, and time it.
3. Compare with the host. A classic cause is a DNS server on the host's own loopback address, which a container can't reach in the same way. Another is a firewall that allows DNS from the host but not from container addresses.

Fix the list: remove the dead server on the host, or set `dns` in the daemon configuration. Recreate the containers, because they keep their old settings.

**Common mistake:** hard-coding `8.8.8.8` in the application's containers. It bypasses internal names, may be blocked, and sends internal host names to a third party.

</details>

## Practice and references

**Exercise:** For each symptom, name the most likely layer and the first command:

1. `getent hosts api` returns nothing, but `docker ps` shows `api` running.
2. The name resolves and `ping` works, but the connection is refused.
3. Everything works from the host, but only one container can't reach `10.20.0.0/16`.
4. TLS handshakes hang, while plain HTTP requests work.

<details>
<summary>Answer key</summary>

1. **Network membership.** `docker inspect -f '{{json .NetworkSettings.Networks}}' api` and the same for the client. They probably don't share a user-defined network.
2. **The application.** It isn't listening on that port or address. Read `/proc/net/tcp` in the target, as in F-054.
3. **Routes or policy for that container's network.** Compare `docker network inspect` with `ip route`. Look for an overlapping range.
4. **Packet size.** The server's certificate message is often the first full-size packet. Run the `ping -M do` test. If size isn't the cause, use `openssl s_client`, as in P-020.

</details>

**References**

- Official: [Networking overview: DNS services](https://docs.docker.com/engine/network/#dns-services) — Reading goal: learn what the embedded server does, and how it chooses upstream servers.
- Official: [Bridge network driver options](https://docs.docker.com/engine/network/drivers/bridge/) — Reading goal: find the MTU option and the differences between bridge types.
- Official: [nginx proxy module: proxy_pass](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass) — Reading goal: read how variables change name resolution and the request path.
- Official: [RFC 2923: TCP problems with path MTU discovery](https://www.rfc-editor.org/info/rfc2923/) — Reading goal: read the description of the black hole problem.
- Study: [Troubleshooting the Docker daemon: networking](https://docs.docker.com/engine/daemon/troubleshoot/#networking) — Reading goal: review DNS problems caused by a resolver on the host's loopback address.

**Related:** [F-054 published ports](../01-foundations/F-054-docker-port-published-but-unreachable.md) · [S-018 dropped connections](S-018-new-connections-dropped-conntrack-and-listen-queue.md) · [S-036 slow DNS in Kubernetes](S-036-kubernetes-dns-ndots-latency.md)
