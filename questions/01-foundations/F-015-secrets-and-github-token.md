# F-015 · Secrets, GITHUB_TOKEN and pull requests from forks

> “Our open-source project's workflow publishes test coverage using an API token stored as a repository secret. It works on our own pull requests but fails on pull requests from contributors' forks. Why, and is that a bug? Also, what can the GITHUB_TOKEN in our workflows actually do?”

**ID:** F-015 · **Band:** Foundations · **Technology:** GitHub Actions · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You know that, apart from `GITHUB_TOKEN`, **secrets aren't passed to workflows triggered from forks**, and that this is a deliberate protection, not a bug: otherwise anyone could open a pull request that prints your secrets.
- You know `GITHUB_TOKEN` is an **automatic, short-lived token** for the repository, that in pull requests from forks it is **read-only**, and that you control its scope with the **`permissions`** key.
- You set **least privilege**: default to read-only contents, and grant write scopes only to the jobs that need them.
- You know secrets are **redacted in logs** but that redaction isn't guaranteed if a value is transformed, so you never print them.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“It's not a bug. GitHub doesn't pass our secrets to a workflow run triggered from a fork, except `GITHUB_TOKEN`. If it did, anyone could fork the project, change the workflow or the test code to send the coverage token somewhere, and open a pull request. So the coverage upload fails on fork PRs by design.

The fix depends on the service. Many coverage services accept uploads from public repositories without a token, or with a token that's safe to expose. Otherwise, I'd skip the upload step when the secret is empty, so the job doesn't fail, and run the upload only on pushes to `main`.

`GITHUB_TOKEN` is a token GitHub creates for each job, scoped to the repository. What it can do depends on the `permissions` we give it. In pull requests from forks it's read-only. Good practice is to set the workflow's default to `contents: read`, then grant extra scopes, like `pull-requests: write` to post a comment, only on the job that needs it. If you specify any permission, the ones you don't list become `none`, which is what we want.”

</details>

## How it works and why

**Secrets.** Secrets are encrypted values stored at organization, repository or environment level and read in workflows as `${{ secrets.NAME }}`. Three rules matter at this level:
1. **Forks:** with the exception of `GITHUB_TOKEN`, secrets are not passed to the runner when a workflow is triggered from a forked repository.
2. **Write access means read access to secrets:** GitHub's secure-use guidance points out that any user with write access to a repository can read all its secrets, by writing a workflow that uses them. So treat repository write access as sensitive, and scope credentials narrowly.
3. **Redaction:** GitHub Actions redacts secret values printed to logs, but because a value can be transformed (for example base64-encoded), redaction isn't guaranteed. Don't echo secrets, even “just to debug”.

**GITHUB_TOKEN.** At the start of each job GitHub creates a token for the repository, available as `secrets.GITHUB_TOKEN` or `github.token`. It's used by actions such as checkout and to call the GitHub API. Key properties:
- **Permissions are configurable** with the `permissions` key at workflow or job level. Each scope can be `read`, `write` or `none`. If you specify the access for any scope, all unspecified scopes are set to `none`. `permissions: {}` turns everything off.
- **Forks:** in pull requests from forked repositories the token has read-only permissions, and you typically can't grant write access there.
- **No recursion:** events caused by `GITHUB_TOKEN` (for example, a push it makes) don't start new workflow runs, apart from a few documented exceptions, which prevents accidental loops.

**Least privilege.** GitHub recommends setting the default permission for `GITHUB_TOKEN` to read-only for repository contents and increasing it per job as needed.

The diagram shows what reaches a run depending on where the pull request came from. Green is available, red is withheld.

```mermaid
flowchart TD
  PR1["Pull request from a branch<br/>in our repository"] -->|"Workflow run"| R1["Secrets: available<br/>GITHUB_TOKEN: as set in permissions"]
  PR2["Pull request from a fork"] -->|"Workflow run"| R2["Secrets: not passed<br/>GITHUB_TOKEN: read-only"]
  R2 -->|"Coverage upload with secret"| F["Step fails or must be skipped"]
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef no fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  class PR1,PR2 src
  class R1 ok
  class R2,F no
```

## Worked example

A least-privilege workflow that tests every pull request, comments on our own pull requests, and uploads coverage only when the secret exists:

```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read          # default for every job

jobs:
  test:
    runs-on: ubuntu-latest
    env:
      COVERAGE_TOKEN: ${{ secrets.COVERAGE_TOKEN }}   # empty on fork pull requests
    steps:
      - uses: actions/checkout@v7
      - run: make test

      - name: Upload coverage (only when the token is available)
        if: ${{ env.COVERAGE_TOKEN != '' }}
        run: ./scripts/upload-coverage.sh

  comment:
    needs: test
    if: github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-latest
    permissions:
      pull-requests: write  # only this job can comment
    steps:
      - run: gh pr comment "$PR" --body "Tests passed" --repo "$REPO"
        env:
          GH_TOKEN: ${{ github.token }}
          PR: ${{ github.event.pull_request.number }}
          REPO: ${{ github.repository }}
```

Notes:
- GitHub's docs say secrets can't be referenced directly in `if:` conditions, and suggest putting the secret in a job-level environment variable and testing that. On fork pull requests the secret is empty, so the step is skipped, not failed.
- The `comment` job runs only when the pull request comes from this repository, not a fork, because a fork's token would be read-only anyway.
- Values from the event are passed through environment variables rather than pasted into the script. That's a good habit, because text from a pull request can't then be interpreted as shell commands.

## What changes if…

**Follow-up:** “Someone suggests switching the trigger to `pull_request_target` so forks get the secret. Is that a good idea?”

<details>
<summary>Worked answer</summary>

Not as a quick fix. `pull_request_target` runs in the context of the base repository, with access to secrets and a token that can write. That's exactly why it's dangerous: if the workflow then checks out and runs the fork's code (its tests, its build scripts), the contributor's code runs with your secrets. GitHub's docs have a dedicated page on using it securely. It's suitable for jobs that don't execute untrusted code, such as labelling a pull request. For coverage from forks, prefer a token-less upload or the skip-if-missing pattern above.

**Common mistake:** “fixing” the fork failure by switching to `pull_request_target` and checking out the pull request's head. That gives every contributor a way to steal your secrets.

</details>

## Practice and references

**Exercise:** In a personal test repository, add `permissions: {}` at the top of a workflow that runs `actions/checkout`. Push and see what happens. Then add `contents: read` and run it again. Explain the difference.

<details>
<summary>Answer key</summary>

With `permissions: {}` the token has no scopes, so checking out a private repository fails with an authentication or “not found” error; for a public repository, checkout may still work because public contents can be read without permissions. Adding `contents: read` grants exactly what checkout needs. This shows the rule that unlisted permissions become `none`, and why you list only what each job needs. No cloud resources are involved; delete the test repository afterwards if you created one.

</details>

**References**

- Official: [Using secrets in GitHub Actions](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets) — Reading goal: confirm that secrets aren't passed to runs triggered from forks.
- Official: [GITHUB_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token) — Reading goal: learn what the automatic token is and why its events don't trigger new runs.
- Official: [Workflow syntax — permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — Reading goal: learn the permission scopes and the rule that unspecified scopes become none.
- Official: [Secure use reference](https://docs.github.com/en/actions/reference/security/secure-use) — Reading goal: read the least-privilege guidance and the limits of log redaction.
- Study: [Securely using pull_request_target](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target) — Reading goal: understand when this trigger is safe and when it exposes secrets.

**Related:** [F-014 read a GitHub Actions workflow](F-014-read-a-github-actions-workflow.md) · [F-006 instance role instead of access keys](F-006-instance-role-instead-of-access-keys.md) · [S-010 secret pushed to a public repository](../03-senior/S-010-secret-pushed-to-public-repository.md)
