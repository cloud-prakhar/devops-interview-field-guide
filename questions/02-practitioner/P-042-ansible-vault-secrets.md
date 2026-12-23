# P-042 · Ansible Vault: what it protects and what it doesn't

> “Our playbooks need a database password. Someone committed it in plain text to `group_vars`. You've been asked to fix it with Ansible Vault. How does Vault work, how would you lay out the files, and once it's encrypted, where can the password still leak?”

**ID:** P-042 · **Band:** Practitioner · **Technology:** Ansible · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Security · **Verified:** 2026-12-23

[← Practitioner index](README.md)

## What I’m listening for

- **Rotate first.** A password committed in plain text is compromised. Git history keeps it, so encrypting the file now doesn't make the old value secret again.
- **Vault encrypts data at rest** in the repository, with AES-256. It decrypts on the control node at run time, with a password supplied through a prompt, a file or a client script. Vault IDs (`--vault-id prod@…`) label which password a file uses.
- **File layout:** a `vars.yml` that refers to `vault_`-prefixed variables, plus an encrypted `vault.yml`. Then `grep` still finds every variable name. File-level encryption can be rekeyed; `encrypt_string` variables can't.
- **Where it still leaks (data in use):**
  - the value lands in plain text on the managed host (that's the point);
  - task output and logs. ansible-core 2.22 masks exact vaulted values in output, but transformed copies (base64, upper-case) aren't masked, so `no_log: true` is still needed.
- **The vault password itself:** never in the repository. Inject it in CI from a secrets store, with separate passwords per environment.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, I'd rotate the database password. It's in Git history, so it has to be treated as known. Encrypting the file now protects the *new* password, not the old one.

Ansible Vault encrypts data with AES-256 so it can sit in the repository safely. At run time, the control node decrypts it with a vault password from a prompt, a password file or a script that fetches it from a secrets manager. I'd use vault IDs, like `--vault-id prod@…`, so dev and prod have different passwords and the encrypted file's header says which one it needs.

Layout: in `group_vars/db/` I'd have a plain `vars.yml` with `db_password: "{{ vault_db_password }}"`, and an encrypted `vault.yml` with `vault_db_password`. Anyone can still grep for where `db_password` comes from without decrypting anything, and the whole file can be rekeyed when we rotate the vault password.

Then the important part: Vault only protects the data at rest. Once decrypted, it's a normal variable:
- **On the managed host** it's written in plain text, for example into a config file. That's intended, so file permissions matter.
- **In output.** Recent ansible-core, 2.22 onwards, masks decrypted vault values in output. But only exact matches. If a task base64-encodes or upper-cases the password, the transformed copy prints in full. So any task that handles secrets still gets `no_log: true`, and I'd use `diff: false` on templates that contain them.
- **The vault password.** It lives in the CI secret store, never in the repository, and only the pipeline and a few people can read the prod one.”

</details>

## How it works and why

**What Vault does.** `ansible-vault` encrypts whole files (`encrypt`, `create`, `edit`, `view`, `rekey`) or single values (`encrypt_string`), producing text that starts with a header such as `$ANSIBLE_VAULT;1.2;AES256;prod`. The `1.2` format includes the vault ID label (`prod`). At run time, Ansible decrypts any vaulted content it loads, using the secrets you supply with `--vault-id label@source`. The source can be `prompt`, a password file, or an executable client script that prints the password, for example one that reads a cloud secrets manager.

**File-level or variable-level?**

| | Encrypt the file (`vault.yml`) | Encrypt a value (`encrypt_string`) |
| --- | --- | --- |
| Readability | Whole file is opaque | Rest of the file stays readable |
| Hides variable names | Yes | No |
| Rotate the vault password | `ansible-vault rekey` | Can't rekey encrypted variables; re-encrypt each one |
| Encrypt tasks or other content | Yes | No, only variables |

The Ansible tips page recommends the indirection pattern: keep a `vars` file with every variable name, and point the sensitive ones at `vault_`-prefixed variables in an encrypted `vault` file. You get file-level encryption and still keep searchability.

**Data at rest versus data in use.** The Vault guide warns that encryption with Ansible Vault *only* protects data at rest. Once content is decrypted, play and plugin authors are responsible for avoiding disclosure. Since ansible-core 2.22, decrypted vault values are registered as secrets and masked in Ansible output. The masking guide lists the limits:
- only exact matches are masked;
- a transformed copy (base64-encoded, URL-encoded, hashed, upper-cased) is a different string and isn't masked unless registered;
- output that bypasses Ansible isn't masked;
- fact and inventory caches aren't masked.

So `no_log: true` remains the tool for tasks that process secrets.

The diagram shows where the secret is protected and where it isn't.

```mermaid
flowchart LR
  REPO["Git repo:<br/>vault.yml (AES-256)"] -->|"checkout"| CTL["control node / CI runner"]
  PW["vault password<br/>from CI secret store"] -->|"--vault-id prod@script"| CTL
  CTL -->|"decrypt in memory"| VAR["db_password variable"]
  VAR -->|"SSH (encrypted in transit)"| HOST["managed host:<br/>/etc/db-client.conf 0600<br/>plain text"]
  VAR -->|"exact value"| OUT1["output: $REDACTED$<br/>(ansible-core 2.22+)"]
  VAR -->|"b64encode / upper"| OUT2["output: printed in full<br/>unless no_log: true"]
  classDef safe fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef use fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef leak fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class REPO,PW,OUT1 safe
  class CTL,VAR,HOST use
  class OUT2 leak
```

## Worked example

**Lab** (real runs, 2026-12-23, ansible-core 2.22.1; the passphrase and password are lab-only values).

**1. Layout and encryption:**

```text
group_vars/db/vars.yml    db_password: "{{ vault_db_password }}"
group_vars/db/vault.yml   vault_db_password: "S3cr3t-lab-only"     (before encryption)

$ ansible-vault encrypt --vault-id prod@secrets/prod.pass group_vars/db/vault.yml
$ head -2 group_vars/db/vault.yml
$ANSIBLE_VAULT;1.2;AES256;prod
30303436316662366432656462313437636363366139653832333134333734313038643436333938
```

Running without the vault password fails before touching any host:

```text
[ERROR]: Attempting to decrypt but no vault secrets found.
```

**2. A run with `-v --diff`**, where one task writes the config and another (deliberately careless) echoes the password:

```text
TASK [Write client config]
@@ -1 +1,2 @@
 user=app
+password=$REDACTED$
TASK [Set password via command (leaky)]
changed: [db1] => {"cmd": ["echo", "setting password $REDACTED$"], … "stdout": "setting password $REDACTED$" …}
```

ansible-core 2.22 masked the exact value in the diff, the command line and the remote output. On the host itself, the file holds the real value, as intended:

```text
$ cat /etc/db-client.conf
user=app
password=S3cr3t-lab-only
```

**3. The limits of masking:**

```yaml
- ansible.builtin.debug: {msg: "pw={{ db_password }}"}
- ansible.builtin.debug: {msg: "b64={{ db_password | b64encode }}"}
- ansible.builtin.debug: {msg: "upper={{ db_password | upper }}"}
- ansible.builtin.debug: {msg: "b64={{ db_password | b64encode }}"}
  no_log: true
```

```text
"msg": "pw=$REDACTED$"
"msg": "b64=UzNjcjN0LWxhYi1vbmx5"          <- decodes straight back to the password
"msg": "upper=S3CR3T-LAB-ONLY"
TASK [Same task with no_log]  ok: [db1]     <- no msg printed at all
```

**4. A single encrypted value**, for a file you want to keep readable:

```text
$ ansible-vault encrypt_string --vault-id prod@secrets/prod.pass 'lab-token-123' --name api_token
api_token: !vault |
          $ANSIBLE_VAULT;1.2;AES256;prod
          3735633334393363316236376437353165…
```

## What changes if…

**Follow-up:** “The team wants to stop typing vault passwords and run playbooks from CI. Where does the vault password live, and how do you rotate it?”

<details>
<summary>Answer</summary>

- **Where it lives:** in the CI system's secret store, or a cloud secrets manager. Give it to Ansible through a vault password client script (`--vault-id prod@get-vault-pass.py`) that reads it at run time, so it never touches disk in the repository. Use separate vault IDs and passwords per environment, so a dev pipeline can't decrypt prod.
- **Who can read it:** only the production deploy pipeline and a small group for break-glass, with access logged.
- **Rotation:** `ansible-vault rekey --vault-id prod@old --new-vault-id prod@new` on every prod-encrypted *file*, in one pull request. Values made with `encrypt_string` can't be rekeyed, which is another reason to prefer the `vault.yml` pattern. Then update the secret in the CI store and remove the old one.
- **Rotating the vault password isn't rotating the secrets.** If the vault password leaked, everything it ever protected (including the copies in Git history) must be treated as exposed, so the database password itself must change too.

**Common mistake:** encrypting the file and closing the ticket. The plain-text password is still in Git history, so the real fix starts with rotating it.

</details>

## Practice and references

**Exercise:** In a scratch directory, create `group_vars/all/vars.yml` and an encrypted `group_vars/all/vault.yml` holding `vault_api_key`, using vault ID `dev` and a password file. Write a playbook against `localhost` that prints the key as-is, and its first four characters. Which outputs are masked on ansible-core 2.22 or later, and how would you fix the one that isn't?

<details>
<summary>Answer key</summary>

- **Setup:** `ansible-vault create --vault-id dev@dev.pass group_vars/all/vault.yml`. `vars.yml` has `api_key: "{{ vault_api_key }}"`. Run with `--vault-id dev@dev.pass`.
- **The key as-is** prints `$REDACTED$`, because it's an exact match of a decrypted vault value.
- **The first four characters** (`{{ api_key[:4] }}`) are a different string, so they print in full. In the lab, `db_password[:4]` printed `S3cr`. That's a partial disclosure, and short substrings also make guessing easier.
- **Fix:** add `no_log: true` to any task that handles the secret or something derived from it. Better still, don't print secrets or parts of them at all. Print a fingerprint you computed deliberately and don't mind showing, or just "set".
- On older ansible-core versions, without automatic masking, both outputs print in full. That's why `no_log` is the reliable control.
- Clean up: delete the scratch directory and the password file.

</details>

**References**

- Official: [Protecting sensitive data with Ansible Vault](https://docs.ansible.com/projects/ansible/latest/vault_guide/vault.html) — Reading goal: read the data-at-rest warning and the masking note for ansible-core 2.22.
- Official: [Encrypting content with Ansible Vault](https://docs.ansible.com/projects/ansible/latest/vault_guide/vault_encrypting_content.html) — Reading goal: compare file-level and variable-level encryption, vault IDs and rekeying.
- Official: [Masking secrets in Ansible output](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_secret_masking.html) — Reading goal: learn what is masked automatically, and the limits such as transformed copies.
- Study: [General tips: keep vaulted variables safely visible](https://docs.ansible.com/projects/ansible/latest/tips_tricks/ansible_tips_tricks.html) — Reading goal: apply the `vars`/`vault` indirection pattern with `vault_` prefixes.

**Related:** [P-040 roles, handlers and variable precedence](P-040-ansible-roles-handlers-variable-precedence.md) · [F-015 secrets and GITHUB_TOKEN](../01-foundations/F-015-secrets-and-github-token.md) · [F-024 Jenkins credentials binding and masking](../01-foundations/F-024-credentials-binding-and-masking.md)
