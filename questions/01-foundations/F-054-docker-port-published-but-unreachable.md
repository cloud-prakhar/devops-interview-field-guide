# F-054 · The container is running, but the browser can't reach it

> “I started my app with `docker run -d -p 8080:8000 myapp`. `docker ps` says it's up, and the logs say it's listening on port 8000. But `curl localhost:8080` gives ‘connection reset by peer’. What does `-p 8080:8000` actually do, and how do you find out what's wrong?”

**ID:** F-054 · **Band:** Foundations · **Technology:** Docker · **Style:** Incident · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Networking · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **You read `-p` correctly:** host port on the left, container port on the right.
- **You know `localhost` is different inside a container.** Each container has its own network, so an app bound to `127.0.0.1` accepts connections only from inside that container.
- **You test in steps:** the mapping, then the app from inside, then the address it's bound to.
- **You use the error as a clue:** “reset” and “refused” point to different places.
- **You know containers don't need published ports to talk to each other,** only a shared network and the container's name.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“`-p 8080:8000` publishes a port: traffic to port 8080 on the host is forwarded to port 8000 in the container. The host port is on the left.

The container has its own network, with its own IP address and its own `localhost`. So for this to work, three things must be true: the mapping exists, the app listens on the container port I mapped, and it listens on an address that outside traffic can reach.

I'd check them in that order. `docker port` shows the mapping. Then I'd test from inside, for example `docker exec` with a request to `127.0.0.1:8000`. If that works, the app is healthy, and the problem is between the host and the app.

The clue here is that inside works and outside gets ‘connection reset’. Something on the host accepted my connection, but nothing took it in the container. My first suspicion is that the app is bound to `127.0.0.1` in the container. Many development servers do that by default. The forwarded traffic arrives on the container's `eth0` interface, not its loopback, so it's rejected.

The fix is to make the app listen on `0.0.0.0` inside the container. If I want it private, I restrict the *host* side: `-p 127.0.0.1:8080:8000`.”

</details>

## How it works and why

**The default network.** Docker connects each container to a virtual switch called a bridge, and gives it a private address such as `172.17.0.2`. Containers can reach out to the internet, but nothing outside the host can start a connection to them until you publish a port.

**Follow one request.** The green path works. The red path is this incident: the traffic arrives on `eth0`, but the app listens only on loopback (`lo`).

```mermaid
flowchart LR
  B["curl localhost:8080<br/>on the host"] -->|"host port 8080"| P["Docker port publishing"]
  P -->|"forward to 172.17.0.2:8000"| E["container eth0"]
  E -->|"app bound to 0.0.0.0:8000"| OK["App answers: 200"]
  E -->|"app bound to 127.0.0.1:8000"| X["Nobody listens on eth0<br/>connection reset"]
  I["docker exec: curl<br/>127.0.0.1:8000"] -->|"container lo"| OK2["App answers: 200<br/>so it looks fine"]
  classDef host fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef net fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class B,I host
  class P,E net
  class OK,OK2 good
  class X bad
```

**What the symptom suggests.**

| Symptom on the host | Likely cause | Check |
| --- | --- | --- |
| Connection reset | Port is published, but nothing listens on that container port or address | App's listening address; the right-hand port |
| Connection refused | Nothing published on that host port, or the container isn't running. From another machine, an app bound to the wrong address also shows as refused | `docker ps`, `docker port` |
| `port is already allocated` at start | Another container has the host port | `docker ps`; choose another host port |
| Works on the host, not from another machine | Published only on `127.0.0.1`, or a firewall or security group | The address in the `PORTS` column |

**`EXPOSE` doesn't publish anything.** It documents which port the image uses. You still need `-p`.

**Publishing is public by default.** `-p 8080:8000` listens on all the host's addresses. The Docker documentation warns that this is insecure by default. It also explains that Docker's own firewall rules can bypass Ubuntu's `ufw`, so a port you believe is blocked may be open. For local work, write `-p 127.0.0.1:8080:8000`.

**Container to container.** Create a network and use names:

- On a **user-defined** network, Docker's built-in Domain Name System (DNS) server resolves container names.
- On the **default** bridge, names don't resolve.
- Use the **container** port, 8000, not the published one. Publishing isn't needed at all.

## Worked example

Real runs on Docker Engine 29.1.3, using Python's built-in web server as the app.

**Reproduce the problem and look from both sides:**

```text
$ docker run -d --name w54 -p 127.0.0.1:18080:8000 python:3.13-slim \
    python -m http.server 8000 --bind 127.0.0.1
$ docker port w54
8000/tcp -> 127.0.0.1:18080
$ curl http://127.0.0.1:18080/
curl: (56) Recv failure: Connection reset by peer
$ docker exec w54 python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000').status)"
200
```

The mapping is right, and the app works from inside. **Now see what it's bound to.** Slim images often have no `ss` or `netstat`, but the kernel file is always there:

```text
$ docker exec w54 cat /proc/net/tcp
  sl  local_address rem_address   st ...
   0: 0100007F:1F40 00000000:0000 0A ...
```

`0A` means listening. `1F40` is hexadecimal for 8000, and `0100007F` is `127.0.0.1` with its bytes reversed. That's the cause. After the fix, without `--bind 127.0.0.1`:

```text
$ docker exec w54 cat /proc/net/tcp
   0: 00000000:1F40 00000000:0000 0A ...
$ curl -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18080/
200
```

**The wrong container port gives the same error.** With `-p 127.0.0.1:18080:80` and the app on 8000, `curl` also reported `Connection reset by peer`. So always check both the port and the address.

## What changes if…

**Follow-up:** “It works now. Next I run a second container, and it can't reach the first one at `http://localhost:8080`. Why, and what should it use?”

<details>
<summary>Worked answer</summary>

In the second container, `localhost` means the second container. Nothing listens there. Put both on a user-defined network and use the first one's name and container port:

```text
$ docker network create n54
$ docker run -d --name api54 --network n54 python:3.13-slim python -m http.server 8000
$ docker run --rm --network n54 alpine:3.22 wget -qO- http://api54:8000/
<!DOCTYPE HTML> ...
$ docker run --rm --network n54 alpine:3.22 wget -qO- http://localhost:8000/
wget: can't connect to remote host: Connection refused
$ docker run --rm alpine:3.22 wget -qO- http://w54:8000/        # default bridge
wget: bad address 'w54:8000'
```

Note that `api54` has no published port at all. That's good practice: publish only what users need to reach.

**Common mistake:** using the container's IP address instead of its name. It works until the container is recreated and gets a different address.

</details>

## Practice and references

**Exercise:** Run `docker run -d --name web -p 127.0.0.1:8088:80 nginx:1.29-alpine`. Then answer:

1. Which address do you open in a browser on the same machine?
2. Can a colleague on your network open it?
3. What happens if you start a second container with the same `-p` value?

Clean up with `docker rm -f web`.

<details>
<summary>Answer key</summary>

1. `http://127.0.0.1:8088`. nginx listens on port 80 inside.
2. No. The host side is bound to loopback only. With `-p 8088:80` they could, unless a firewall stops them.
3. It fails, with exit code 125. In my run the message was `Bind for 127.0.0.1:18080 failed: port is already allocated`. The container is created but not started, so remove it before trying again with another host port.

</details>

**References**

- Official: [Port publishing and mapping](https://docs.docker.com/engine/network/port-publishing/) — Reading goal: learn the `-p` forms and the warning about publishing on all addresses.
- Official: [Bridge network driver](https://docs.docker.com/engine/network/drivers/bridge/) — Reading goal: compare user-defined bridges with the default bridge.
- Official: [Packet filtering and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/) — Reading goal: understand why `ufw` rules may not apply to published ports.
- Study: [Networking overview](https://docs.docker.com/engine/network/) — Reading goal: read the DNS services section, then try the two-container exercise yourself.

**Related:** [F-022 debug with dig and curl](F-022-debug-a-url-with-dig-and-curl.md) · [P-053 Compose networks](../02-practitioner/P-053-docker-compose-multi-container-startup.md) · [S-053 name resolution and packet-size failures](../03-senior/S-053-docker-dns-and-mtu-failures.md)
