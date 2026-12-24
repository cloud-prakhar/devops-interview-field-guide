# P-053 · The Compose stack works on the second try

> “We have an nginx proxy, an API and PostgreSQL in Docker Compose. On a fresh machine the API crashes at start-up, and if you run `docker compose up` again, it works. Someone wants to add `sleep 30`. Also, right now the proxy can connect straight to the database, and the password is in the Compose file. How would you fix the stack properly?”

**ID:** P-053 · **Band:** Practitioner · **Technology:** Docker · **Style:** Hands-on · **Roles:** DevOps, SRE · **Domains:** Networking, Reliability, Security · **Verified:** 2026-12-24

[← Practitioner index](README.md)

## What I’m listening for

- **Started isn't ready.** Plain `depends_on` controls order only. You need a health check and `condition: service_healthy`.
- **A health check that tests the real thing,** including PostgreSQL's temporary first-start server.
- **The app still needs retries.** Compose orders the start; it doesn't help if the database restarts later.
- **Networks as boundaries:** the proxy shares a network with the API, not with the database.
- **Secrets as files, and you know their limits** in Compose.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“This is a race. On a fresh machine, PostgreSQL has to create its data directory first, which takes a few seconds. Compose starts the API as soon as the database *container* is running, not when the database accepts connections. The second time, the data directory exists, so the database starts faster and the API wins the race.

`sleep 30` is a guess: too long on a fast machine, too short on a slow one. I'd add a health check to the database with `pg_isready`, and set the API's `depends_on` to `condition: service_healthy`. Then Compose waits for a real signal. I'd do the same between the proxy and the API.

I'd also make the API retry its first connection for a limited time. Compose helps only at start-up. If the database restarts at 3 a.m., only the application can deal with that.

For isolation, I'd create two networks. `front` has the proxy and the API; `back` has the API and the database. Containers can only reach others on a shared network, so the proxy can't even resolve the name `db`. I'd mark `back` as `internal`, so the database has no route out, and publish only the proxy's port.

For the password, I'd use Compose secrets. The value is mounted as a file under `/run/secrets`, only in the services that list it, and it doesn't show up in the environment. The source file stays out of Git.”

</details>

## How it works and why

**What `depends_on` can wait for.**

| Condition | Waits until the dependency… | Use for |
| --- | --- | --- |
| `service_started` (default) | has been started | Services that can handle a missing dependency |
| `service_healthy` | passes its health check | Databases, queues, APIs |
| `service_completed_successfully` | exits with code 0 | Migrations, seed jobs |

**Names and ports.** Compose creates a network for the project and registers each service name in Docker's built-in Domain Name System (DNS) server, at `127.0.0.11`. The API connects to `db:5432`: service name, **container** port. Published ports are only for traffic from outside. IP addresses change when containers are recreated, so never put one in configuration.

**Networks as boundaries.** If you define no networks, every service can reach every other one. With two networks, the API is the only member of both, so it's the only path to the data. `internal: true` also removes the network's route to the outside.

In the diagram, green arrows are allowed connections, and dashed ones don't exist: there's no route and no name.

```mermaid
flowchart LR
  U["Browser"] -->|"127.0.0.1:18053"| PX["proxy<br/>nginx"]
  subgraph FRONT["network: front"]
    PX -->|"http://api:8000"| API["api<br/>Flask + Gunicorn"]
  end
  subgraph BACK["network: back (internal)"]
    API -->|"db:5432"| DB["db<br/>PostgreSQL"]
    DB -->|"writes"| V[("volume pgdata")]
  end
  S["secret file<br/>/run/secrets/db_password"] -->|"mounted"| API
  S -->|"mounted"| DB
  PX -.->|"no shared network:<br/>name doesn't resolve"| DB
  DB -.->|"no route out"| NET["Internet"]
  classDef edge fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef app fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef data fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef sec fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  class U,PX,NET edge
  class API app
  class DB,V data
  class S sec
  linkStyle 0,1,2,3 stroke:#15803d,stroke-width:2px
  linkStyle 6,7 stroke:#dc2626,stroke-width:2px
```

**A detail that catches people.** On first start, the official PostgreSQL image runs a temporary server while it initialises, and that one listens only on its Unix socket. A plain `pg_isready` uses the socket, so it can report success too early. Adding `-h 127.0.0.1` checks TCP, which only the final server answers.

**What Compose secrets are and aren't.** They keep values out of the environment, `docker inspect` output and the Compose file. But with a `file:` source, it's an ordinary file on the host, mounted into the container. There's no encryption. Protect the host file, and in larger environments use a proper secret store.

## Worked example

Real runs with Docker Compose v5.1.3. The essential parts of `compose.yaml`:

```yaml
services:
  proxy:
    image: nginx:1.29-alpine
    ports: ["127.0.0.1:18053:8080"]
    volumes: ["./nginx.conf:/etc/nginx/conf.d/default.conf:ro"]
    networks: [front]
    depends_on:
      api: {condition: service_healthy}

  api:
    build: .          # its Dockerfile has a HEALTHCHECK on /healthz
    environment:
      DB_HOST: db
      DB_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    networks: [front, back]
    depends_on:
      db: {condition: service_healthy}

  db:
    image: postgres:17-alpine
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    volumes: ["pgdata:/var/lib/postgresql/data"]
    networks: [back]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U postgres"]
      interval: 2s
      timeout: 2s
      retries: 15

networks:
  front:
  back:
    internal: true

volumes:
  pgdata:

secrets:
  db_password:
    file: ./secrets/db_password.txt
```

**First, reproduce the crash** with `service_started` and no data volume yet:

```text
$ docker compose ps -a
SERVICE   STATUS
api       Exited (1) 4 seconds ago
db        Up 5 seconds (healthy)
$ docker compose logs api | tail -1
psycopg.OperationalError: connection failed: connection to server at "172.18.0.2", port 5432 failed: Connection refused
```

The name resolved, but nothing was listening yet. That's a timing problem, not a network problem.

**Then the fixed version on a fresh volume:**

```text
$ docker compose up -d --wait        # returned after 12 s
$ docker compose ps
SERVICE   STATUS                    PORTS
api       Up 6 seconds (healthy)    8000/tcp
db        Up 11 seconds (healthy)   5432/tcp
proxy     Up Less than a second     80/tcp, 127.0.0.1:18053->8080/tcp
```

**Check the boundaries and the secret:**

```text
$ docker compose exec proxy getent hosts api
172.18.0.2        api  api
$ docker compose exec proxy getent hosts db ; echo $?
2
$ docker compose exec api sh -c 'env | grep -i pass'
DB_PASSWORD_FILE=/run/secrets/db_password
```

**Check the data.** After `docker compose down` and `up`, the hit counter continued from 2 to 3. `docker compose down -v` would have removed the volume as well.

## What changes if…

**Follow-up:** “Good. Now we add database migrations. The API must not start until they've finished, and in production we'll run three copies of the API. Where do the migrations go?”

<details>
<summary>Worked answer</summary>

Use a separate one-time service with the same image, and wait for it to succeed:

```yaml
  migrate:
    build: .
    command: ["python", "migrate.py"]
    environment: {DB_HOST: db, DB_PASSWORD_FILE: /run/secrets/db_password}
    secrets: [db_password]
    networks: [back]
    depends_on:
      db: {condition: service_healthy}
  api:
    depends_on:
      migrate: {condition: service_completed_successfully}
```

If migrations run inside the API's start-up instead, three copies run them at the same time and may collide. A separate step runs once, has its own logs, and stops the release if it fails.

During a rollout, the old and new API versions run side by side, so each migration must work with both. Add a column first; remove the old one in a later release.

**Common mistake:** believing `depends_on` protects a running system. It applies when Compose starts the services. If the database restarts afterwards, only connection retries in the application will help.

</details>

## Practice and references

**Exercise:** A teammate sets `DB_HOST: localhost` and publishes the database with `ports: ["5432:5432"]`, “so the API can reach it”. It works when they run the API directly on their laptop, but not in Compose. Explain both results and give the right configuration.

<details>
<summary>Answer key</summary>

- **On the laptop:** `localhost:5432` is the published port, so it works.
- **In Compose:** `localhost` is the API container itself, where nothing listens on 5432. Connection refused.
- **Fix:** `DB_HOST: db` and port 5432. Remove the `ports` entry, because containers on a shared network don't need it.

`5432:5432` also exposes the database on all the host's addresses. If you need a local client, publish it in a development-only override file as `127.0.0.1:5432:5432`. On an `internal` network, attach the database to a second network for that.

</details>

**References**

- Official: [Control startup order in Compose](https://docs.docker.com/compose/how-tos/startup-order/) — Reading goal: learn the three `depends_on` conditions.
- Official: [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/) — Reading goal: understand service names, container ports and custom networks.
- Official: [Secrets in Compose](https://docs.docker.com/compose/how-tos/use-secrets/) — Reading goal: see how `_FILE` variables and `/run/secrets` work together.
- Study: [Use Compose in production](https://docs.docker.com/compose/how-tos/production/) — Reading goal: list what should differ from your development file.

**Related:** [F-054 published ports](../01-foundations/F-054-docker-port-published-but-unreachable.md) · [F-055 volumes](../01-foundations/F-055-docker-volumes-bind-mounts-lost-database.md) · [S-055 design a reliable containerised application](../03-senior/S-055-docker-reliable-application-architecture.md)
