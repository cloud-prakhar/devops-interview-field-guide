# F-055 · We recreated the database container and the data is gone

> “A colleague updated our test PostgreSQL container: they removed it and ran it again with the same command. Now the tables are gone. They swear that restarting it never lost anything before. What happened, can we get the data back, and how should it have been set up?”

**ID:** F-055 · **Band:** Foundations · **Technology:** Docker · **Style:** Incident · **Roles:** DevOps, SRE · **Domains:** Reliability, Databases · **Verified:** 2026-12-24

[← Foundations index](README.md)

## What I’m listening for

- **Restart and recreate are different.** Restarting keeps the same container. Removing and running again makes a new one.
- **Stop and look before cleaning up.** The data may still be in an unnamed (anonymous) volume, and a `prune` could destroy it.
- **You choose the right storage:** a named volume for application data, a bind mount for files you manage on the host, `tmpfs` for temporary data.
- **You can prove the fix** by removing the container on purpose and checking the data.
- **A volume isn't a backup.**

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A restart keeps the same container, with the same storage, so nothing was lost before. This time they removed the container and created a new one, and the new one started with empty storage.

Before anything else, I'd ask everyone not to run any `docker prune` command, because the data may still exist. The official PostgreSQL image declares a volume for its data folder. If you don't name one, Docker creates an anonymous volume with a long random name. Removing the container with plain `docker rm` leaves that volume behind. The new container just got a different one.

So I'd list the volumes, find the older one by its creation date, and check it read-only. Then I'd start a PostgreSQL container of the same major version with that volume mounted at the data folder, and verify the tables. If they'd used `docker rm -v` or `--rm`, the anonymous volume would have been deleted too, and we'd need a backup.

To set it up properly, I'd use a named volume, for example `-v pgdata:/var/lib/postgresql/data`, so any new container finds the same data. Then I'd test it by deleting the container and recreating it. And I'd still take regular dumps, because a volume protects us from losing the container, not from a bad `DELETE` or a dead disk.”

</details>

## How it works and why

**Where container data can live.**

| | Writable layer | Named volume | Bind mount | `tmpfs` |
| --- | --- | --- | --- | --- |
| Where | The container's own layer | A folder managed by Docker | A host path you choose | Memory |
| Survives restart | Yes | Yes | Yes | No |
| Survives `docker rm` | **No** | Yes | Yes | No |
| Best for | Nothing you need to keep | Databases, uploads | Source code in development, config files | Temporary or sensitive files |
| Watch out for | Easy to lose data | Needs its own backups | Depends on host paths and permissions | Uses memory |

**Anonymous volumes.** An image can declare a data folder with a `VOLUME` instruction. If you don't mount something there, Docker creates a volume with a random name. The documentation describes the behaviour that matters here:

- It survives `docker rm`, but is destroyed if the container was started with `--rm`.
- A new container doesn't reuse it. It gets a new, empty one.

The diagram shows both setups. In the red one, each new container gets a fresh volume, and the old data is stranded. In the green one, both containers point to the same name.

```mermaid
flowchart LR
  subgraph A["No volume named"]
    A1["db container, first"] -->|"mounts"| V1[("random volume 76ade9…<br/>your tables")]
    A1 -->|"docker rm + docker run"| A2["db container, second"]
    A2 -->|"mounts"| V2[("new random volume<br/>empty")]
  end
  subgraph B["Named volume"]
    B1["db container, first"] -->|"mounts"| P[("pgdata<br/>your tables")]
    B1 -->|"docker rm + docker run"| B2["db container, second"]
    B2 -->|"mounts the same name"| P
  end
  classDef cont fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef good fill:#dcfce7,stroke:#15803d,color:#14532d
  class A1,A2,B1,B2 cont
  class V1,V2 bad
  class P good
```

**Two mount surprises.**

- Mounting an **empty volume** over a folder that has files in the image copies those files into the volume first. Mounting a **bind mount**, or a volume that already has content, hides them.
- With `-v`, a mistyped host path is silently created as an empty directory. The longer `--mount type=bind,…` form gives an error instead, so it's safer.

## Worked example

Real run with `postgres:17-alpine` on Docker Engine 29.1.3. The password is a lab value.

**Reproduce it.** The table survives a restart, but not a recreate:

```text
$ docker run -d --name db55 -e POSTGRES_PASSWORD=lab-only postgres:17-alpine
$ docker exec db55 psql -U postgres -c "create table notes(t text); insert into notes values ('keep me');"
$ docker inspect -f '{{range .Mounts}}{{.Type}} {{.Name}} -> {{.Destination}}{{end}}' db55
volume 76ade95ec33f… -> /var/lib/postgresql/data
$ docker restart db55 && docker exec db55 psql -U postgres -tc 'select * from notes'
 keep me
$ docker rm -f db55
$ docker run -d --name db55 -e POSTGRES_PASSWORD=lab-only postgres:17-alpine
$ docker exec db55 psql -U postgres -tc 'select * from notes'
ERROR:  relation "notes" does not exist
```

**Recover it.** Find volumes by date, then mount the right one:

```text
$ docker volume ls -q | xargs docker volume inspect -f '{{.CreatedAt}} {{.Name}}' | sort
$ docker rm -f db55
$ docker run -d --name db55 -e POSTGRES_PASSWORD=lab-only \
    -v 76ade95ec33f…:/var/lib/postgresql/data postgres:17-alpine
$ docker exec db55 psql -U postgres -tc 'select * from notes'
 keep me
```

**Do it properly,** and prove it by deleting the container:

```text
$ docker volume create pg55
$ docker run -d --name db55 -e POSTGRES_PASSWORD=lab-only \
    --mount type=volume,src=pg55,dst=/var/lib/postgresql/data postgres:17-alpine
  (create a table, docker rm -f db55, run the same command again)
$ docker exec db55 psql -U postgres -tc 'select * from notes'
 named volume
$ docker volume rm pg55
Error response from daemon: remove pg55: volume is in use - [5b2e369d…]
```

Docker refuses to delete a volume that a container still uses, even a stopped one.

**The path matters.** Check the image's documentation for the data folder of the version you use. A volume mounted at the wrong path looks fine, but holds nothing.

## What changes if…

**Follow-up:** “Fine, we have a named volume now. Do we still need backups? And could I just copy the volume's folder while the database is running?”

<details>
<summary>Worked answer</summary>

Yes, you need backups. A volume lives on one host. It doesn't protect against a failed disk, a dropped table, or someone running `docker compose down -v`, which removes the project's named volumes.

And no, don't copy the files of a running database. They may change during the copy, so the result can be inconsistent. Use one of these:

- **A logical dump, while it runs:** `docker exec db55 pg_dump -U postgres mydb > mydb.sql`.
- **A cold copy:** stop the database, then archive the volume using a temporary container:

```bash
docker stop db55
docker run --rm -v pg55:/data:ro -v "$PWD":/backup alpine:3.22 \
  tar czf /backup/pg55.tgz -C /data .
```

In my run that produced a 4.4 MB archive. Copy backups off the host, and test restoring one.

**Common mistake:** running `docker volume prune` or `docker system prune --volumes` to free disk space without checking. By default they remove *anonymous* volumes that no container uses, and a stranded database volume is exactly that. Adding `--all` to `docker volume prune` removes unused named volumes too.

</details>

## Practice and references

**Exercise:** For each, choose a named volume, a bind mount, `tmpfs` or nothing:

1. Uploaded user pictures for a small web app.
2. Your source code, so edits appear immediately in a development container.
3. A decrypted key the app needs only while running.
4. A one-off `docker run --rm` that prints a version number.

Then explain why a container running as user 10001 may get `Permission denied` when writing to a bind mount.

<details>
<summary>Answer key</summary>

1. Named volume, with backups. For several hosts, use object storage instead.
2. Bind mount.
3. `tmpfs`. It's held in memory and disappears when the container stops.
4. Nothing.

Linux checks numeric user IDs, and a bind mount keeps the host's ownership. If the folder belongs to user 1000 on the host and isn't writable by others, user 10001 in the container can't write. I reproduced this: `touch: /b/f: Permission denied`. Give the folder the right owner, or run the container with a matching user ID. Don't use `chmod 777`.

</details>

**References**

- Official: [Volumes](https://docs.docker.com/engine/storage/volumes/) — Reading goal: read about named and anonymous volumes, and mounting over existing data.
- Official: [Bind mounts](https://docs.docker.com/engine/storage/bind-mounts/) — Reading goal: compare how `-v` and `--mount` treat a missing host path.
- Official: [Prune unused Docker objects](https://docs.docker.com/engine/manage-resources/pruning/) — Reading goal: know exactly what each prune command deletes.
- Study: [Docker Learn: Keep data with volumes and bind mounts](https://docs.docker.com/learn/content/keep-data-with-volumes-and-bind-mounts/) — Reading goal: follow the guided exercise and repeat the delete-and-recreate test.

**Related:** [F-009 EBS, instance store, EFS or S3](F-009-choose-ec2-storage.md) · [F-051 the container lifecycle](F-051-docker-architecture-and-container-lifecycle.md) · [P-039 StatefulSet versus Deployment](../02-practitioner/P-039-kubernetes-statefulset-versus-deployment.md)
