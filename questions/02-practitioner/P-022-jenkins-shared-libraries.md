# P-022 · Jenkins shared libraries: structure, versions and trust

> “Forty teams copy the same Jenkinsfile logic for building, scanning and publishing images. You want a shared library. How is it structured, how do teams pin a version, and what's the security difference between a trusted and an untrusted library?”

**ID:** P-022 · **Band:** Practitioner · **Technology:** Jenkins · **Style:** Concept · **Roles:** DevOps, Cloud Platform · **Domains:** Architecture, Security · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- You know the **directory layout**:
  - `vars/` for global variables and custom steps (a `call` method);
  - `src/` for Groovy classes;
  - `resources/` for files loaded with `libraryResource`.
- You load it with **`@Library('name@version') _`** and know how the default version, implicit loading and override settings interact.
- You **pin versions** (tags) for stability and test changes before release, for example with a pull request ref or Replay.
- You understand **trust**:
  - global libraries can be **trusted** and run outside the Groovy sandbox;
  - folder-level libraries are **always untrusted**;
  - so who can change a trusted library effectively has administrator power.
- You keep heavy work in **shell steps on agents**, not in Groovy on the controller.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“A shared library is a Git repository with a fixed layout. `vars/` holds global variables: a file `vars/buildImage.groovy` with a `call` method becomes a step `buildImage(...)` in every Jenkinsfile. `src/` holds ordinary Groovy classes, and `resources/` holds files like templates, loaded with `libraryResource`.

An administrator registers it under the global pipeline libraries with a name, a retrieval method (usually Git) and a default version. A Jenkinsfile then starts with `@Library('platform-lib@v2.3.0') _`. If ‘Load implicitly’ is set, every pipeline gets it automatically at the default version. If ‘Allow default version to be overridden’ is set, teams can ask for another version.

For stability I'd release the library with tags and have teams pin a major version tag. Library changes get tested before release: you can point a test Jenkinsfile at `@Library('platform-lib@pull/123/head')`, and for untrusted libraries you can use Replay to try edits.

The security point is trust. A global library can be marked trusted, which means its code runs outside the Groovy sandbox and can call any Jenkins or Java API. That's powerful, so anyone who can merge to that repository can effectively run arbitrary code on the controller, and the repository needs the same protection as Jenkins admin access. Folder-level libraries are always untrusted and run in the sandbox like normal pipeline code.

Finally, I'd keep the library thin: it should orchestrate `sh` steps that run on agents, not do heavy work in Groovy, because Groovy runs on the controller.”

</details>

## How it works and why

**Layout** (from the Jenkins documentation):

```text
platform-lib/
├── vars/
│   ├── buildImage.groovy      # custom step: buildImage(...)
│   └── buildImage.txt         # optional help text shown in the UI
├── src/
│   └── org/example/ci/Tags.groovy
└── resources/
    └── org/example/ci/trivy.yaml
```

- **`vars/*.groovy`** become global variables named after the file. A `call` method lets the variable be used like a step. In `vars/` you can also define a whole declarative pipeline inside `call`; a build can run only one declarative pipeline.
- **`src/`** uses a normal Java package structure.
- **`resources/`** files are read as strings with `libraryResource 'org/example/ci/trivy.yaml'`.

**Where libraries are defined.**

| Defined at | Trusted? | Notes |
| --- | --- | --- |
| Manage Jenkins » System » Global Trusted Pipeline Libraries | Can be trusted | Can call any Java, Groovy, Jenkins or plugin API |
| Global library configured by someone with only Overall/Manage | Untrusted | Runs in the Groovy sandbox |
| A folder | Always untrusted | Scoped to pipelines in that folder |
| Automatic (for example the GitHub Groovy Libraries plugin) | Untrusted | Loaded on the fly by name |

**Versions.**
- The **default version** is used when the library is loaded implicitly, or when a pipeline names it without a version (`@Library('platform-lib') _`). Without a default, the pipeline must give one.
- **Allow default version to be overridden** lets `@Library('platform-lib@v3') _` choose another branch, tag or commit.
- Pin to **tags**, not a moving branch, so a library change can't silently break forty pipelines at once.
- To test a pull request before merging, use `@Library('platform-lib@pull/<number>/head') _`.

**Replay and trust.** For untrusted libraries you can Replay a build with edited library sources to try a fix. The documentation notes Replay isn't supported for trusted libraries.

**Why trust matters.** A trusted library's code runs with the controller's full permissions. Anyone who can change it can read every credential Jenkins holds or change Jenkins itself. Protect the library repository like admin access: required reviews from the platform team, signed or protected tags, and no direct pushes.

**Keep Groovy light.** Pipeline Groovy runs on the controller. The Pipeline Best Practices guide recommends keeping logic in shell scripts or tools on agents and using Groovy only to glue steps together.

The diagram shows how a Jenkinsfile gets library code. Blue is the team's repository, purple the library, green the agent where the work runs.

```mermaid
flowchart LR
  J["Team Jenkinsfile<br/>@Library('platform-lib@v2.3.0') _"] -->|"controller fetches tag v2.3.0"| L["platform-lib repo<br/>vars/, src/, resources/"]
  L -->|"buildImage() runs as Groovy on controller"| C["Pipeline engine"]
  C -->|"sh steps sent to agent"| A["Agent: docker build,<br/>trivy scan, push"]
  classDef team fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef lib fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef agent fill:#dcfce7,stroke:#15803d,color:#14532d
  class J team
  class L,C lib
  class A agent
```

## Worked example

`vars/buildImage.groovy` in the library. Names, registry and paths are examples; it wasn't run for this article.

```groovy
// vars/buildImage.groovy
def call(Map args = [:]) {
    String image = args.image ?: error('buildImage: image is required')
    String tag   = args.tag ?: env.GIT_COMMIT?.take(12)

    writeFile file: '.trivy.yaml', text: libraryResource('org/example/ci/trivy.yaml')

    // Heavy work happens in shell on the agent, not in Groovy on the controller.
    withEnv(["IMAGE=${image}", "TAG=${tag}"]) {
        sh '''
            docker build -t "$IMAGE:$TAG" .
            trivy image --config .trivy.yaml --exit-code 1 "$IMAGE:$TAG"
        '''
    }
    return "${image}:${tag}"
}
```

A team's `Jenkinsfile`:

```groovy
@Library('platform-lib@v2') _

pipeline {
    agent { label 'docker' }
    stages {
        stage('Image') {
            steps {
                script {
                    def ref = buildImage(image: 'registry.example.com/team-a/api')
                    echo "Built ${ref}"
                }
            }
        }
    }
}
```

Release process for the library:
1. Pull request with tests, for example using JenkinsPipelineUnit or a test job that loads `@Library('platform-lib@pull/<number>/head') _`.
2. Platform team review.
3. Tag `v2.4.0` and move the `v2` tag.

Teams on `@v2` get the fix at their next build; a breaking change becomes `v3`, which teams adopt deliberately.

## What changes if…

**Follow-up:** “A team lead asks for write access to the trusted global library so they can add a helper quickly. What do you say, and what do you offer instead?”

<details>
<summary>Answer</summary>

Not directly. Merge rights to a trusted library are equivalent to Jenkins administrator access, because its code runs outside the sandbox on the controller and can reach every credential. Offer instead:
- a pull request to the library, reviewed by the platform team, with a fast review time so it isn't a bottleneck;
- or a **folder-level library** for their team's helpers, which is always untrusted, runs in the sandbox, and only affects their folder.

If a helper needs an unsafe API, the platform team can wrap that one call safely in the trusted library and expose a narrow step.

**Common mistake:** making every library trusted “to avoid sandbox approval prompts”. It removes the sandbox's protection for all code in it and turns every library contributor into a potential administrator.

</details>

## Practice and references

**Exercise:** Design the layout and the versioning rules for a library that provides three steps: `buildImage`, `deployHelm` and `notifyChat`. Say which parts go in `vars/`, `src/` and `resources/`, whether it should be trusted, and how teams pin it.

<details>
<summary>Answer key</summary>

Put the three steps in `vars/buildImage.groovy`, `vars/deployHelm.groovy` and `vars/notifyChat.groovy`, each with a `call(Map args)`. Put shared logic, such as tag calculation or chart value merging, in classes under `src/org/example/ci/`. Put templates like a scanner config or a default Helm values file under `resources/org/example/ci/`. None of these steps needs APIs outside the sandbox, because they run shell commands and built-in steps, so configure it **untrusted** and avoid the administrator-level risk. Release with semantic version tags, move a major tag such as `v1`, and have teams write `@Library('platform-lib@v1') _`. Test changes with a pull request ref before tagging. No Jenkins changes are needed to answer.

</details>

**References**

- Official: [Extending with Shared Libraries](https://www.jenkins.io/doc/book/pipeline/shared-libraries/) — Reading goal: learn the layout, global and folder libraries, trust, versions, resources and testing pull requests.
- Official: [Pipeline Best Practices](https://www.jenkins.io/doc/book/pipeline/pipeline-best-practices/) — Reading goal: keep Groovy small and work on agents.
- Official: [In-process Script Approval](https://www.jenkins.io/doc/book/managing/script-approval/) — Reading goal: understand the Groovy sandbox and why trusted code bypasses it.
- Official: [Pipeline: Groovy Libraries plugin](https://plugins.jenkins.io/pipeline-groovy-lib/) — Reading goal: see the plugin that provides `@Library` and library configuration.
- Study: [JenkinsPipelineUnit](https://github.com/jenkinsci/JenkinsPipelineUnit) — Reading goal: unit test library steps before release.

**Related:** [F-023 declarative pipeline anatomy](../01-foundations/F-023-declarative-pipeline-anatomy.md) · [F-024 credentials binding and masking](../01-foundations/F-024-credentials-binding-and-masking.md) · [P-014 reusable workflows versus composite actions](P-014-reusable-workflows-versus-composite-actions.md)
