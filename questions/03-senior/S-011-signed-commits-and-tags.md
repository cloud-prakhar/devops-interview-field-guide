# S-011 · Require and verify signed commits and release tags

> “Security wants proof that every release came from an approved person or system. Set up commit and tag signing, enforce it on GitHub, and make the release pipeline refuse a tag that isn't signed by an allowed key. What does a ‘Verified’ badge actually prove?”

**ID:** S-011 · **Band:** Senior · **Technology:** Git and GitHub · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Security · **Also:** GitHub Actions · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You can set up **signing** with SSH keys (simplest) or GPG: `gpg.format ssh`, `user.signingkey`, `commit.gpgsign`, `tag.gpgSign`.
- You verify **locally and in CI** against an **allowed signers list** you control (`gpg.ssh.allowedSignersFile`). You know a valid signature from an **unknown key** must fail.
- You enforce it on GitHub with the **“Require signed commits”** rule, and you know commits merged through the web UI are **signed by GitHub**, which changes what the signature proves.
- You protect **release tags** separately: rulesets on tags restricting who can create or update them, and a pipeline that runs `git verify-tag` before building.
- You can say what a signature does and doesn't prove, and handle **key rotation and revocation**.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First, set up signing. For most people SSH signing is easiest: `git config gpg.format ssh`, point `user.signingkey` at a public key, and set `commit.gpgsign` and `tag.gpgSign` to true. Each person uploads that key to GitHub as a signing key. GPG works too and supports expiry and revocation in the key itself.

On GitHub, a ruleset on `main` with ‘Require signed commits’ rejects pushes containing commits that aren't signed and verified. One important detail: when a pull request is merged with the web UI, GitHub creates the merge or squash commit and signs it with its own key. So on `main`, a Verified badge often proves ‘GitHub created this commit on behalf of whoever merged it’, not that the author signed their code. That's fine if the controls are the pull request rules: reviews, required checks and who may merge.

For releases, the strongest control is the tag. Tag rulesets restrict who can create, update or delete `v*` tags, so only the release managers or a release app can. Then the release workflow verifies the tag before building: `git verify-tag "$TAG"` against an allowed-signers file that lives outside the repository being built, or is pinned to a reviewed version. Otherwise an attacker could add their own key in the same change. A tag signed by an unknown key prints ‘No principal matched’ and exits non-zero, which fails the job.

A signature proves the holder of a key signed that object. It doesn't prove the code was reviewed or is safe. And if the key is stolen, it proves nothing, so keys live on hardware tokens where possible, and rotation uses validity dates in the allowed-signers file.”

</details>

## How it works and why

**Signing formats.** Git can sign commits and tags with GPG (OpenPGP), SSH keys or X.509 (S/MIME). GitHub's documentation says SSH signatures are the simplest to generate, while a GPG key can expire or be revoked, information the signature can carry.

**Local configuration (SSH):**

```bash
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519_signing.pub
git config --global commit.gpgsign true
git config --global tag.gpgSign true
git config --global gpg.ssh.allowedSignersFile ~/.config/git/allowed_signers
```

The **allowed signers** file maps identities (principals) to public keys. The `git-config` documentation describes it as “ssh public keys which you are willing to trust”. Its format comes from `ssh-keygen(1)` and supports options such as `namespaces="git"` and `valid-after` / `valid-before` dates for rotation. Without it, Git can say the signature is mathematically valid but can't say **who** signed.

**Verification results.**
- `git verify-commit` and `git verify-tag` exit 0 only for a good signature from an allowed key.
- `git log --format='%G?'` prints `G` for good, `N` for no signature, and other letters for other cases, such as `B` for a bad signature.
- `git verify-tag` on a lightweight tag fails, because there is no tag object to sign.

**On GitHub.**
- Commits and tags with verifiable signatures show **Verified**. With **vigilant mode**, unsigned commits by you show **Unverified**, and a commit whose author differs from the committer can show **Partially verified**.
- **Persistent verification**: once verified on push, the status is recorded and stays verified in that repository network, even if the key is later rotated (the REST API exposes `verified_at`).
- **Web UI commits are signed by GitHub** using its `web-flow` GPG key.
- **Require signed commits** (ruleset or branch protection): pushes must contain only signed and verified commits. An unsigned commit must be rebased with a signature and force-pushed.

**What a signature proves.** That someone with that private key signed that exact commit or tag object. It doesn't prove review, intent or safety. Combine it with pull request rules, protected tags, and build provenance (artifact attestations) to connect “who released” with “what was built”.

The diagram shows the release path and where each check happens. Blue is the developer side, purple GitHub's enforcement, green the release pipeline.

```mermaid
flowchart LR
  D["Release manager<br/>git tag -s v1.4.0"] -->|"push tag"| R["Tag ruleset on v*<br/>only release-managers may create"]
  R -->|"tag created"| W["Release workflow<br/>on: push tags v*"]
  W -->|"git verify-tag with<br/>pinned allowed_signers"| V{"Good signature<br/>from allowed key?"}
  V -->|"yes"| B["Build, attest, publish"]
  V -->|"no: No principal matched"| X["Job fails, nothing published"]
  classDef dev fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef gh fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class D dev
  class R,W gh
  class V,B ok
  class X bad
```

## Worked example

Real output from a local test with Git 2.43 and two throwaway SSH keys. Only `release-bot@example.com`'s key is in the allowed signers file.

```text
$ cat allowed_signers
release-bot@example.com namespaces="git" ssh-ed25519 AAAAC3Nza...

$ git tag -s v1.4.0 -m "v1.4.0" && git verify-tag v1.4.0
Good "git" signature for release-bot@example.com with ED25519 key SHA256:19ioMuLv...
$ echo $?
0

$ git log -2 --format='%h %G? %s'
7d46d0e N Unsigned change
7525788 G Release 1.4.0

# A tag signed by a key that is NOT in allowed_signers:
$ git verify-tag v1.4.1
Good "git" signature with ED25519 key SHA256:eeuLs675...
No principal matched.
$ echo $?
1

# A lightweight tag has nothing to verify:
$ git verify-tag v1.4.2
error: v1.4.2: cannot verify a non-tag object of type commit.
```

Note the second case: the signature is cryptographically “good”, but no trusted principal matches, so verification fails. That's exactly what should stop a release.

The release workflow's first job. The allowed-signers file comes from a separate, protected repository, pinned to a reviewed commit:

```yaml
on:
  push:
    tags: ['v*']
permissions:
  contents: read
jobs:
  verify-tag:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: actions/checkout@v7
        with:
          repository: <your-org>/release-signers
          ref: 3f2c1e9a7b4d5c6e8f9012a3b4c5d6e7f8091a2b   # reviewed commit
          path: signers
      - name: Verify release tag signature
        run: |
          git fetch --force origin "refs/tags/${GITHUB_REF_NAME}:refs/tags/${GITHUB_REF_NAME}"
          git -c gpg.format=ssh \
              -c gpg.ssh.allowedSignersFile="$PWD/signers/allowed_signers" \
              verify-tag "$GITHUB_REF_NAME"
```

`GITHUB_REF_NAME` is used through the environment, not interpolated into the script with `${{ }}`, to avoid script injection. The fetch makes sure the annotated tag object, not only the commit, is present.

## What changes if…

**Follow-up:** “A release manager's laptop was stolen. Their signing key wasn't on a hardware token. What do you do, and do old releases become untrusted?”

<details>
<summary>Answer</summary>

Contain first:
- remove the key from their GitHub account's signing keys;
- update the allowed-signers file. Either delete the key, or give it a `valid-before` date set to the time of the theft. With a cut-off date, tags signed earlier still verify, and anything newer is rejected. The `git-config` documentation explains that Git checks the committer or tagger timestamp against the window, and warns this gives no security guarantee, because whoever signs controls that timestamp. A thief could backdate a tag, so deleting the key is safer once you've re-signed what you need.

Then audit: list tags and commits signed with that key since the theft window (`git log --format='%H %G? %GK'`, `git for-each-ref refs/tags`), and check the release workflow and tag ruleset logs for unexpected tags. On GitHub, persistent verification means previously verified commits stay marked Verified, so the audit must come from your own records, not the badge. Issue a new key, on a hardware token this time, and re-sign anything you need to re-release.

**Common mistake:** keeping the allowed-signers file in the same repository and branch as the code being released. Whoever can push a malicious tag can usually also add their own key in that commit, and the check passes.

</details>

## Practice and references

**Exercise:** In a scratch directory, generate two SSH keys, configure SSH signing, create an allowed-signers file containing only the first key, and sign one tag with each key. Show the different `git verify-tag` results and exit codes. Then add `valid-before` to the first key's line with a date in the past and verify again.

<details>
<summary>Answer key</summary>

The tag signed with the first key prints `Good "git" signature for <principal>` and exits 0. The tag signed with the second key prints a good signature but `No principal matched.` and exits 1. After adding a `valid-before` date earlier than the signing time to the first key's line, verifying its tag fails too. With Git 2.43 and OpenSSH 9 the message is `key has expired: verify time … > valid-before …` followed by `No principal matched.` Everything is local; delete the scratch directory and keys afterwards.

</details>

**References**

- Official: [About commit signature verification](https://docs.github.com/en/authentication/managing-commit-signature-verification/about-commit-signature-verification) — Reading goal: learn the statuses, vigilant mode, persistent verification and web-flow signing.
- Official: [Available rules for rulesets: Require signed commits](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets) — Reading goal: see how signed-commit enforcement treats new branches and updates.
- Official: [git-config: gpg.* settings](https://git-scm.com/docs/git-config) — Reading goal: configure `gpg.format`, `user.signingkey` and `gpg.ssh.allowedSignersFile`.
- Official: [git-verify-tag](https://git-scm.com/docs/git-verify-tag) — Reading goal: verify tags in scripts using the exit code.
- Official: [ssh-keygen(1): ALLOWED SIGNERS](https://man7.org/linux/man-pages/man1/ssh-keygen.1.html) — Reading goal: learn the allowed-signers format, `namespaces` and validity options.
- Study: [Sigstore gitsign](https://github.com/sigstore/gitsign) — Reading goal: compare keyless signing with long-lived keys.

**Related:** [P-012 rulesets, CODEOWNERS and required checks](../02-practitioner/P-012-rulesets-codeowners-and-required-checks.md) · [L-009 release governance and separation of duties](../04-lead/L-009-release-governance-separation-of-duties.md) · [S-010 secret pushed to a public repository](S-010-secret-pushed-to-public-repository.md)
