# DevOps Interview Field Guide

Prepare for DevOps, SRE and Cloud Platform interviews with experience-based questions, worked answers, troubleshooting scenarios and architecture diagrams across AWS, Azure and Google Cloud.

Every question here is written the way an interviewer actually asks it: one spoken question, a little context, and room for you to think. Each article then shows what a strong answer sounds like, teaches the mechanism behind it, works through a realistic example, answers a follow-up, and gives you a practice task with an answer key and official references.

> **Independence statement.** This is an independent, original study guide. The scenarios draw on the *kinds* of problems faced by large product companies, cloud providers, consultancies, financial institutions and data platforms. They are not real interview questions from any company. Nothing here is endorsed by, affiliated with, or describes the hiring process or scoring rubric of any employer or vendor. Product names belong to their owners.

## Contents

- [Start here](#start-here)
- [Browse](#browse)
- [How to study](#how-to-study)
- [Run a mock interview](#run-a-mock-interview)
- [How each article is built](#how-each-article-is-built)
- [Contributing and checks](#contributing-and-checks)

## Start here

### By experience

Experience bands overlap on purpose. Choose by the **scope of what you are responsible for**, not only by years.

| If you… | Start with | Then try |
| --- | --- | --- |
| Are new to DevOps or have up to ~2 years: you run tasks and read results | [Foundations](questions/01-foundations/README.md) | Practitioner |
| Have ~3–5 years: you deploy and debug services on your own | [Practitioner](questions/02-practitioner/README.md) | Foundations for gaps, Senior to stretch |
| Have ~5–8 years: you design for failure and lead incidents | [Senior](questions/03-senior/README.md) | Practitioner and Lead |
| Have ~8–12 years: you own cross-team decisions, budgets and risk | [Lead](questions/04-lead/README.md) | Senior |

At around five or eight years, read the introduction of both adjacent bands and pick the one that matches your current scope.

### By role

Job titles vary between companies. The [role map](indexes/by-role.md) groups questions for **DevOps**, **SRE** (site reliability engineering) and **Cloud Platform** work.

### By technology or domain

- [Questions by technology](indexes/by-technology.md): AWS, Git and GitHub, GitHub Actions, Linux, Jenkins, Terraform, Python, Docker, Kubernetes, Ansible, Azure, Google Cloud, Monitoring and Observability (Prometheus, Grafana and the ELK Stack).
- [Questions by domain](indexes/by-domain.md): architecture, reliability, networking, databases, analytics, security, performance, cost and FinOps, and Well-Architected reviews.

## Browse

<!-- BEGIN GENERATED: counts -->

| Band | Experience | Published | Concepts | Hands-on | Incidents | Architecture | Decisions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Foundations](questions/01-foundations/README.md) | Fresher to 2 years | 60 | 21 | 17 | 12 | 6 | 4 |
| [Practitioner](questions/02-practitioner/README.md) | 3–5 years | 60 | 9 | 18 | 17 | 11 | 5 |
| [Senior](questions/03-senior/README.md) | 5–8 years | 60 | 6 | 10 | 19 | 15 | 10 |
| [Lead](questions/04-lead/README.md) | 8–12 years | 60 | 3 | 6 | 13 | 20 | 18 |
| **Total** | | **240** | 39 | 51 | 61 | 52 | 37 |

Counts are generated from the articles themselves. See the [coverage report](indexes/coverage-report.md) for technology, role and domain totals and any remaining gaps.

<!-- END GENERATED: counts -->

## How to study

1. **Pick one band and one technology.** Read only the spoken question at the top of an article.
2. **Answer aloud before revealing anything.** Time yourself: about 2 minutes for a concept, 5 for a hands-on task, 10 for an incident or design. Record yourself if you can.
3. **Reveal the model answer** and compare it against *What I’m listening for*. Did you hit those signals, or just similar words?
4. **Read *How it works and why*** even when you got it right. The follow-up questions come from there.
5. **Do the practice exercise.** Most need only a laptop. Optional cloud labs explain the costs and the teardown.
6. **Open the official reference** with the reading goal in mind. Five focused minutes beats an hour of skimming.
7. Revisit missed questions after a few days. Then move to the adjacent band for the same technology to see how the expectations change.

A suggested four-week sequence for someone studying alone:

| Week | Focus |
| --- | --- |
| 1 | Linux, Git and networking fundamentals in your band, then one AWS, Azure or Google Cloud networking question |
| 2 | Delivery: GitHub Actions or Jenkins, Terraform, and one Python automation question |
| 3 | Containers and reliability: Docker, then Kubernetes probes, rollouts and incidents, then monitoring with Prometheus, Grafana and ELK, and SLOs |
| 4 | Design and decisions: architecture, cost and Well-Architected questions, then a full mock round |

## Run a mock interview

The [mock interviews](mock-interviews/README.md) folder has at least one timed round per band. Each round uses existing questions, adds answered follow-ups, and ends with evaluation criteria. Ask a friend to play the interviewer, or read the question aloud yourself and keep strict time.

## How each article is built

Each question is one Markdown file, for example `questions/02-practitioner/P-001-three-tier-orders-on-aws.md`. It contains:

1. The spoken question and a metadata line: stable ID, band, primary technology, style, roles, domains and the date its sources were last verified.
2. **What I’m listening for**: signals that separate understanding from memorisation.
3. **How I’d answer in the interview**: a first-person answer you could say aloud, hidden until you try.
4. **How it works and why**: the mechanism, step by step, with Mermaid diagrams wherever order, topology or recovery matter.
5. **Worked example**: commands, configuration, calculations or decision tables, with assumptions and verification.
6. **What changes if…**: an answered follow-up and a common mistake.
7. **Practice and references**: an exercise with an answer key, official documentation and a study resource, each with a reading goal.

IDs never change once published, even if a title does. Question styles are **Concept**, **Hands-on**, **Incident**, **Architecture** and **Decision**.

## Contributing and checks

Read the [contribution guide](CONTRIBUTING.md) and copy the [article template](templates/question-template.md). The repository includes a standard-library Python validator and index generator:

```bash
python3 tools/fieldguide.py build                 # regenerate every index from the articles
python3 tools/fieldguide.py check                 # progress mode: structure, links, metadata, stale indexes
python3 tools/fieldguide.py check --mode release  # strict: also fails on coverage gaps
python3 -m unittest tools/test_fieldguide.py      # tests for the validator itself
```

**Licence:** the written content is licensed under [CC BY 4.0](LICENSES/CC-BY-4.0.txt) and the code in `tools/` (and code blocks in articles) under the [MIT License](LICENSES/MIT.txt). See [LICENSE](LICENSE) for which files each covers and how to give credit.
