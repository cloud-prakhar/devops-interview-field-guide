# F-024 · Use a secret in a Jenkins pipeline without leaking it

> “A Jenkins pipeline needs an API token to push a release. Show me how you'd store it, use it in a step, and make sure it never ends up in the build log.”

**ID:** F-024 · **Band:** Foundations · **Technology:** Jenkins · **Style:** Hands-on · **Roles:** DevOps, Cloud Platform · **Domains:** Security · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- You store the token as a **Jenkins credential**, referenced by an ID, never written in the `Jenkinsfile` or the repository.
- You bind it only where needed: the **`credentials()` helper** in `environment`, or **`withCredentials`** around the steps that use it.
- You use **single quotes** in `sh` steps so the **shell** expands the variable, not Groovy, and you can explain why.
- You know **masking** is a safety net, not a guarantee: a changed or encoded value isn't masked.
- You think about **who can use the credential**: credential scope and who can change the `Jenkinsfile` that uses it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd add the token in Jenkins as a ‘Secret text’ credential with a clear ID, for example `release-api-token`, ideally stored in a folder scoped to the team's jobs rather than globally. The `Jenkinsfile` only contains the ID.

In the pipeline I'd bind it as narrowly as possible: `withCredentials([string(credentialsId: 'release-api-token', variable: 'TOKEN')]) { … }` around the one step that needs it. In declarative pipelines, `environment { TOKEN = credentials('release-api-token') }` on that stage also works. For a username and password credential, the helper also creates `_USR` and `_PSW` variables.

The important detail is quoting. I'd write `sh 'curl -H "Authorization: Bearer $TOKEN" …'` with single quotes, so the shell reads the variable from the environment. With double quotes, Groovy pastes the secret into the command text before it's sent to the agent. The Jenkins docs warn that it can then show in process listings on the agent.

Jenkins masks the exact secret value in the console log, but that's a backstop. If a script base64-encodes it or prints part of it, it won't be masked. So I'd avoid `set -x` around it, never echo it, and make sure only trusted people can change the `Jenkinsfile`, because anyone who can edit it could send the secret somewhere else.”

</details>

## How it works and why

**Credentials in Jenkins.** The Jenkins documentation says credentials “are stored in an encrypted form on the controller” and are handled in pipelines only through their IDs. Credentials can be **global** (available throughout Jenkins), stored for a specific **folder or item**, or belong to a **user**. Common types are:
- secret text;
- username and password;
- secret file;
- SSH private key;
- certificate.

A pipeline refers to them by **ID**, so the value never appears in the repository.

**Two ways to bind them.**
- **`credentials('id')` in `environment`**, a declarative helper. For secret text, the variable holds the value. For username and password, `VAR` holds `user:password` and Jenkins adds `VAR_USR` and `VAR_PSW`. For a secret file, the variable holds the path of a temporary file.
- **`withCredentials([...]) { … }`**, from the Credentials Binding plugin. It binds one or more credentials only inside the block, which keeps the exposure short. The Snippet Generator in the Jenkins UI writes it for you.

**Why single quotes.** Pipelines are Groovy. A double-quoted Groovy string (`"…$TOKEN…"`) is **interpolated by Groovy** before the command is sent to the agent, so the secret becomes part of the command text. The Jenkins documentation says: “Groovy string interpolation should never be used with credentials”, because typical process listings can expose it. With single quotes, Groovy sends the text `$TOKEN` unchanged, and the shell on the agent reads it from the environment.

**Masking.** While a credential is bound, Jenkins replaces its exact value in the console output with `****`. The Jenkins documentation shows the limit: if the value is changed (its example drops a `%` from `sec%ret` through interpolation), the result “will not be masked”. Encoding, splitting or printing part of a secret also defeats masking.

**Who can reach the secret.** A credential is only as safe as the code allowed to use it. If anyone can open a pull request whose `Jenkinsfile` runs with production credentials, they can exfiltrate them. Keep powerful credentials in folders whose jobs build only trusted branches, and require review for `Jenkinsfile` changes.

The diagram compares the two quoting styles. Red is the unsafe path, green the safe one.

```mermaid
flowchart LR
  C["Credential<br/>release-api-token"] -->|"withCredentials binds TOKEN"| G{"How is sh quoted?"}
  G -->|"double quotes: Groovy interpolates"| U["Command text contains the secret<br/>visible to process listings"]
  G -->|"single quotes: text stays $TOKEN"| S["Agent shell reads TOKEN<br/>from its environment"]
  S -->|"output scanned"| M["Exact value masked as ****"]
  classDef c fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  class C,G c
  class U bad
  class S,M ok
```

## Worked example

A release stage that uses a secret-text credential with the ID `release-api-token`. The API URL is a placeholder; the example wasn't run for this article.

```groovy
pipeline {
    agent { label 'linux' }
    stages {
        stage('Publish release') {
            when { branch 'main' }
            steps {
                withCredentials([string(credentialsId: 'release-api-token', variable: 'TOKEN')]) {
                    // Single quotes: the agent's shell expands $TOKEN, Groovy never sees the value.
                    sh '''
                        set +x
                        curl --fail -sS -X POST \
                          -H "Authorization: Bearer $TOKEN" \
                          -F "file=@dist/app.tar.gz" \
                          https://releases.example.com/api/upload
                    '''
                }
            }
        }
    }
}
```

The same with a username and password credential and the declarative helper:

```groovy
stage('Push image') {
    environment {
        REGISTRY = credentials('registry-login')   // also sets REGISTRY_USR and REGISTRY_PSW
    }
    steps {
        sh 'echo "$REGISTRY_PSW" | docker login registry.example.com -u "$REGISTRY_USR" --password-stdin'
    }
}
```

The unsafe version to spot in review:

```groovy
// WRONG: double quotes make Groovy insert the secret into the command text.
sh "curl -H 'Authorization: Bearer ${TOKEN}' https://releases.example.com/api/upload"
```

## What changes if…

**Follow-up:** “A pipeline prints `****` where the token should be, but someone found the token in an archived log anyway. How could that happen?”

<details>
<summary>Answer</summary>

Masking only replaces the exact value. Possible routes:
- a script printed it encoded (base64, URL-encoded) or in pieces;
- a tool wrote it into a file that was archived as an artifact;
- the token was used outside the binding's block, for example copied into another variable that was printed after the block ended;
- it was in a test report or debug output that isn't the console log.

Treat it as exposed: revoke and rotate the token first, then delete the affected logs and artifacts, then fix the script.

**Common mistake:** relying on masking as the control. The controls are a narrowly scoped credential, single-quoted commands, no `set -x` or debug output around secrets, and review of who can change the pipeline.

</details>

## Practice and references

**Exercise:** Review this step and list every problem: `sh "set -x; export T=${TOKEN}; echo token is ${TOKEN.take(4)}...; ./deploy.sh"`, where `TOKEN` comes from `withCredentials`. Rewrite it safely.

<details>
<summary>Answer key</summary>

Problems: double quotes make Groovy interpolate the secret into the command text; `set -x` would print the expanded commands; `export T=…` copies the secret into another variable; and `TOKEN.take(4)` prints part of the secret, which masking won't catch. A safe version is `sh './deploy.sh'` inside the `withCredentials` block, with `deploy.sh` reading `TOKEN` from its environment and never printing it. If a command needs the token as an argument, use single quotes, for example `sh 'tool --token "$TOKEN"'`, though reading it from the environment or a file is better because arguments are visible to other processes on the agent.

</details>

**References**

- Official: [Using a Jenkinsfile: Handling credentials](https://www.jenkins.io/doc/book/pipeline/jenkinsfile/) — Reading goal: read the `credentials()` helper, `_USR`/`_PSW`, and the string interpolation warning.
- Official: [Using credentials](https://www.jenkins.io/doc/book/using/using-credentials/) — Reading goal: learn the credential types and where they can be stored.
- Official: [Credentials Binding plugin](https://plugins.jenkins.io/credentials-binding/) — Reading goal: use `withCredentials` and see how log masking works.
- Official: [Pipeline Syntax: environment](https://www.jenkins.io/doc/book/pipeline/syntax/) — Reading goal: see where the `environment` directive can appear.
- Study: [OWASP Top 10 CI/CD Security Risks](https://owasp.org/projects/top-10-cicd-security-risks) — Reading goal: read about poisoned pipeline execution and insufficient credential hygiene.

**Related:** [F-015 secrets and the GITHUB_TOKEN](F-015-secrets-and-github-token.md) · [F-023 declarative pipeline anatomy](F-023-declarative-pipeline-anatomy.md)
