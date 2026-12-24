# L-054 · Container builds and registries cost more every month: decide what to fix

> “Finance has noticed that our container build and registry costs have tripled in a year, while the number of services grew by 20%. We have 300 services. One architect wants bigger build machines, another wants to delete every image older than a week, and a third wants everyone on Alpine. You have one quarter and two engineers. What do you do, and what will it save?”

**ID:** L-054 · **Band:** Lead · **Technology:** Docker · **Style:** Decision · **Roles:** Cloud Platform, DevOps · **Domains:** Cost, Performance · **Verified:** 2026-12-24

[← Lead index](README.md)

## What I’m listening for

- **Break the bill down first:** build minutes, storage, data transfer. Each has a different cause.
- **You know what storage really counts:** *unique* layers, not the sum of image sizes.
- **You evaluate each proposal with numbers,** including what it could break.
- **Retention is a reliability decision.** Deleting by age alone can remove what production runs.
- **You include people's time,** both what engineers wait for and what the project itself costs.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Costs tripled while services grew 20%, so this isn't growth. It's accumulation or waste. I'd split the bill into build minutes, storage and transfer, per team, before choosing anything.

My guess, to be checked: storage grows because nothing is ever deleted, and every build adds new layers. Registries store identical layers once, so what matters is how much is *new* in each build. If a team installs its dependencies after copying the code, every commit stores a new copy of all its dependencies.

Now the three proposals. Bigger machines: they help only if builds are limited by CPU. If they're slow because nothing is cached, we'd pay more to repeat the same work faster. Deleting everything older than a week: that saves money and causes an outage, because some services run images that are months old. And Alpine for everyone: the base layers are shared and stored once, so it saves very little here, and costs migration and compatibility work.

I'd do three things instead, in this order. First, retention rules based on use: keep whatever is deployed plus the rollback versions, and expire the rest. That's quick, and stops the growth. Second, fix layer order and share the build cache through our templates, so new layers get small and builds get short. Third, copy images once to each region where they run, instead of pulling them across regions every time.

With the numbers I'd assume for this case, that's roughly 80% less. The larger benefit is shorter waiting time for developers. I'd put a dashboard and a budget alert on cost per build, so it doesn't creep back.”

</details>

## How it works and why

**Where the money goes.**

| Cost | Driver | What reduces it | What doesn't |
| --- | --- | --- | --- |
| Build minutes | Builds × duration | Cache, layer order, skipping unchanged services | Bigger machines, if the wait isn't CPU |
| Storage | *New* bytes per build × retention | Small changing layers, retention by use | A smaller shared base |
| Transfer | Bytes pulled × distance | Regional copies, caches on the nodes | More tags |
| People | Waiting, clean-up by hand | Fast feedback, automation | — |

**How layers are shared.** A registry stores each layer once, by its hash. A hundred images on the same base store that base once. So the useful number is *unique bytes per build*, not image size.

**Deleting isn't freeing.** Removing a tag or manifest only removes the reference. The layers stay until garbage collection finds that nothing uses them. In a self-hosted registry, you run that yourself, and the documentation says the registry should be read-only or stopped meanwhile. Managed registries do it for you after their lifecycle rules run.

**Retention by use.** In the diagram, each image goes through the checks from left to right, and only the ones with no reason to stay reach the red end.

```mermaid
flowchart LR
  I["Image digest"] -->|"check 1"| D{"Deployed in any<br/>environment?"}
  D -->|"yes"| K["Keep"]
  D -->|"no"| R{"Rollback candidate?<br/>last 30 production releases"}
  R -->|"yes"| K
  R -->|"no"| L{"Legal hold or<br/>audit requirement?"}
  L -->|"yes"| AR["Move to cheaper<br/>archive storage"]
  L -->|"no"| A{"Older than 30 days,<br/>or 7 for pull requests?"}
  A -->|"no"| K
  A -->|"yes"| X["Delete manifest"]
  X -->|"garbage collection"| F["Layers nobody<br/>uses are freed"]
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef keep fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef arch fill:#ede9fe,stroke:#7c3aed,color:#3b0764
  classDef del fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class I,D,R,L,A q
  class K keep
  class AR arch
  class X,F del
```

Most registries' lifecycle rules know only tags, counts and ages. They don't know what's deployed. So have the deployment step add a protected tag, such as `deployed-prod`, and exclude it from the rule, or run your own clean-up that reads the running digests first. Always preview: Amazon ECR, for example, has a lifecycle policy preview, and applies rules within about 24 hours.

**Comparing the options:**

| Option | Saving | Risk | Effort | Decision |
| --- | --- | --- | --- | --- |
| Retention by use | High, quickly | Medium: preview, protect deployed digests | 2 weeks | **First** |
| Templates: layer order, shared cache | High, and faster builds | Low | 6 weeks | **Second** |
| Regional copies | Medium | Low | 2 weeks | **Third** |
| Bigger build machines | Uncertain | Low | Days | Only for builds proven to need CPU |
| Delete everything older than 7 days | High | **Outages** | Days | No |
| Alpine for everyone | Low | Compatibility | Months | No; let teams choose |

## Worked example

**Unique bytes against apparent size.** Real run with a local `registry:3`. Two repositories with ten builds each. In `shared`, only a small application layer changes. In `fat`, a 20 MB dependency layer is rebuilt each time as well, because of bad layer order. A small script adds up the layer sizes from the manifests, once per tag and once per unique digest:

```text
shared: 10 tags: logical 444.1 MB, stored  47.1 MB
fat:    10 tags: logical 644.2 MB, stored 247.2 MB
```

The images look similar in size (44 MB and 64 MB compressed), but the second repository stores five times more, all of it from the order of two lines in a Dockerfile.

**Deleting and freeing are two steps.** I deleted 8 of the 10 `fat` manifests through the API, then ran garbage collection:

```text
before:                      241 MB
after deleting 8 manifests:  241 MB
after garbage collection:     86 MB
```

If you delete images and the bill stays the same, this is the first thing to check. (For a self-hosted registry: `registry garbage-collect --dry-run <config>` shows what would be removed.)

### Worked cost exercise

All prices and volumes are hypothetical. Replace them with your own.

**Assumptions:** 300 services × 12 builds a day × 22 working days = 79,200 builds a month. Storage is USD 0.10 per GB-month, build time USD 0.006 a minute, transfer between regions USD 0.02 per GB.

**Today,** after 12 months without deleting anything:

| Item | Calculation | USD a month |
| --- | --- | ---: |
| Build time | 79,200 × 9 min × 0.006 | 4,277 |
| Storage | 79,200 × 0.12 GB new × 12 months = 114,048 GB × 0.10 | 11,405 |
| Transfer | 60,000 GB × 0.02 | 1,200 |
| **Total** | | **16,882** |

Storage also grows by another USD 950 every month.

**After the three changes:**

| Item | Calculation | USD a month |
| --- | --- | ---: |
| Build time | 79,200 × 4 min × 0.006 | 1,901 |
| Shared cache and builders | estimate | 900 |
| Storage, 30 days | 79,200 × 0.025 GB = 1,980 GB × 0.10 | 198 |
| Storage, 30 releases each | 300 × 30 × 0.025 = 225 GB × 0.10 | 23 |
| Transfer, each release copied once | 225 GB × 0.02 | 5 |
| **Total** | | **3,026** |

That's about **USD 13,860 a month less, or 82%**. Most of it (USD 11,200) comes from storage, so retention goes first.

**People's time:** 5 minutes less for 79,200 builds is up to 6,600 hours a month. Developers don't wait for every build, so I wouldn't convert it to money. I'd report the median time to feedback instead.

**Break-even:** two engineers for a quarter might cost USD 90,000 in this example. At 13,860 a month, that's paid back in about 6.5 months. If your bill is a tenth of this, the full project isn't worth it: set the retention rule and stop there.

**What I'd check every month:** cost per 1,000 builds, new GB per build for the ten largest repositories, cache hit rate, and number of failed pulls with `manifest unknown`. The last one shows if retention is too aggressive, and must stay at zero.

## What changes if…

**Follow-up:** “Your retention rule has been live for three weeks. A service is rolled back to a version from four months ago, and the image is gone. The team is furious. What went wrong, and what do you do?”

<details>
<summary>Worked answer</summary>

**Now:** pause the rule. Look for the image elsewhere: another region's copy, a host that still has it (`docker save` there, load and push), or the archive. If there isn't one, rebuild from the commit. That may not give the same result, because base images and packages have changed, so it has to be tested like a new release. At the same time, ask whether fixing forward is quicker.

**Why it happened:** the rule kept 30 production releases. A team that releases twice a day passes that in 15 working days. A count means something different for each team. And I checked the rule against what was *deployed*, but not against how far back teams really roll back.

**Changes:** keep 30 releases *or* 180 days, whichever is longer. The storage cost is small, as the calculation shows. Announce deletions as a report two weeks before, and move old releases to archive storage before deleting them for good.

I'd also ask why a four-month-old version was needed. Perhaps a customer is on an old release, and then it's not “old” but supported, and should be marked as such.

**Common mistake:** switching off retention for good after an incident like this. Fix the rule, and keep the preview.

</details>

## Practice and references

**Exercise:** A team's repository grows by 400 GB a month. Its image is 1.1 GB, built 40 times a day. Another team's image is 2.5 GB, with the same number of builds, but it grows by only 15 GB a month. Explain the difference, and say what you'd look at first.

<details>
<summary>Answer key</summary>

With 22 working days, both have 880 builds a month. The first adds 400 / 880 ≈ 0.45 GB per build, about 40% of its image. The second adds 15 / 880 ≈ 17 MB, less than 1%.

The second team's large layers (runtime, dependencies, perhaps a model) don't change, so they're stored once. In the first, something large changes with every build. Look at `docker history` for two builds in a row, and find the first layer that differs. Typical causes: `COPY . .` before the dependency installation, a build number or timestamp early in the file, or an `apt-get upgrade` whose result is different each time.

The bigger image is the cheaper one here. Image size alone is a poor cost target.

</details>

**References**

- Official: [Registry garbage collection](https://distribution.github.io/distribution/about/garbage-collection/) — Reading goal: understand why deleting a manifest doesn't free space, and the read-only requirement.
- Official: [Amazon ECR lifecycle policies](https://docs.aws.amazon.com/AmazonECR/latest/userguide/LifecyclePolicies.html) — Reading goal: see how rules are evaluated, and use the preview.
- Official: [Cache storage backends](https://docs.docker.com/build/cache/backends/) — Reading goal: compare cache types and the `min` and `max` modes before estimating a saving.
- Official: [Amazon ECR private image replication](https://docs.aws.amazon.com/AmazonECR/latest/userguide/replication.html) — Reading goal: check how regional copies are configured.
- Study: [Optimize cache usage in builds](https://docs.docker.com/build/cache/optimize/) — Reading goal: turn its advice into a review checklist for shared templates.

**Related:** [P-052 smaller images and faster builds](../02-practitioner/P-052-docker-multi-stage-build-cache.md) · [L-014 hosted or self-hosted runners](L-014-hosted-versus-self-hosted-runners-cost.md) · [S-054 a full Docker host](../03-senior/S-054-docker-host-disk-cpu-memory-saturation.md)
