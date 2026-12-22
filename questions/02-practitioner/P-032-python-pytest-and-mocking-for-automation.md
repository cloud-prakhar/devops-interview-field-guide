# P-032 · Test automation scripts with pytest and mocks

> “Your team's backup-pruning script deletes files and posts to a chat webhook. It has no tests, and everyone is nervous to change it. How would you test it without deleting real backups or spamming the channel?”

**ID:** P-032 · **Band:** Practitioner · **Technology:** Python · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Architecture · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **Separate decisions from side effects.** A pure `plan()` function decides what to delete and is easy to test; a thin layer does the deleting and posting.
- **Use real files in a temporary directory** (`tmp_path`) instead of mocking the filesystem, plus `parametrize` for the edge cases.
- **Mock only the boundary you don't own**, such as the HTTP call. **Patch where the name is looked up**, not where it was defined.
- **`autospec`** so a mock rejects calls the real function would reject. You also know its limit with `**kwargs`.
- **`monkeypatch`** for environment variables, undone automatically after each test, and a dry run as the default, with tests for it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“I'd restructure it slightly first, so the risky decision is testable on its own.

I'd pull out a `plan(directory, keep)` function that returns which files to keep and which to delete, without touching anything. Most of the tests target that. Using pytest's `tmp_path`, I create real dummy backup files with real names, plus a file that isn't a backup, and use `parametrize` to cover several `keep` values. I'd test the business rules directly: the newest N are kept, first-of-month backups are always kept, and unrelated files are ignored.

Then I'd test the side effects. I'd check that a dry run, which is the default, deletes nothing, and that `apply=True` deletes exactly the planned files from the temp directory.

For the webhook, I'd mock the HTTP call with `mock.patch(..., autospec=True)` and assert it was called once, with the right message and a timeout. The key detail is patching where the code looks the name up. If the module does `from requests import post`, I patch `prune.post`; patching `requests.post` does nothing and a real request goes out. Environment variables like the webhook URL I'd set with `monkeypatch.setenv`, which pytest undoes after each test.

These tests run in well under a second with no network, so they can run in CI on every change.”

</details>

## How it works and why

**Structure for testability.** Code that mixes decisions with deletions forces you to mock everything. Keep the decision pure (inputs in, a result out) and the side effects thin. Most tests then need no mocks at all.

**pytest tools used here.**

| Tool | What it gives you |
| --- | --- |
| `tmp_path` fixture | A fresh temporary directory, as a `pathlib.Path`, unique to each test |
| `@pytest.mark.parametrize` | One test function run with several input and expected-output pairs |
| `monkeypatch.setenv` / `delenv` / `setattr` | Changes that pytest undoes after the test or fixture finishes |

**`unittest.mock` essentials.**
- **Where to patch.** The `unittest.mock` docs say to patch objects in the namespace where they are looked up. `from requests import post` copies the name into `prune`, so the code calls `prune.post`. Replacing `requests.post` afterwards doesn't change `prune.post`.
- **`autospec=True`** (or `create_autospec`) builds the mock from the real object's signature. Calls with the wrong number of arguments raise `TypeError`, and misspelled attributes raise `AttributeError`.
- **Its limit.** If the real function accepts `**kwargs`, as `requests.post(url, data=None, json=None, **kwargs)` does, autospec accepts any keyword, typos included. Assert the exact call with `assert_called_once_with`.

**What not to mock.** Don't mock the filesystem when a temporary directory works. Don't mock your own pure functions. Mock the network, the clock if you need to, and third-party services.

The diagram shows the split: the pure planner gets most of the tests, the side-effect layer is tested with a temporary directory and a mocked HTTP boundary, and the real webhook is never reached.

```mermaid
flowchart LR
  T["pytest tests"] -->|"tmp_path files,<br/>parametrize"| PL["plan(): pure decision"]
  T -->|"tmp_path, apply=True"| PR["prune(): unlink files"]
  PR -->|"calls"| N["notify()"]
  N -->|"prune.post patched<br/>autospec=True"| M["mock: asserts URL,<br/>message, timeout"]
  N -.->|"never reached in tests"| W["real chat webhook"]
  T -->|"monkeypatch.setenv"| E["BACKUP_WEBHOOK_URL"]
  classDef test fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef pure fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef effect fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef ext fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class T,E test
  class PL pure
  class PR,N,M effect
  class W ext
```

## Worked example

**The code under test** (`prune.py`):

```python
"""Prune old database backups: keep the newest N and every first-of-month backup."""
import datetime as dt
import os
import re
from pathlib import Path

from requests import post        # imported by name: tests must patch prune.post

NAME = re.compile(r"db-(\d{4}-\d{2}-\d{2})\.sql\.gz$")

def plan(directory: Path, keep: int):
    """Return (keep, delete) lists of paths. Pure logic, no side effects."""
    dated = sorted(
        ((dt.date.fromisoformat(m[1]), p) for p in directory.iterdir() if (m := NAME.match(p.name))),
        reverse=True,
    )
    kept = {p for _, p in dated[:keep]} | {p for d, p in dated if d.day == 1}
    return ([p for _, p in dated if p in kept], [p for _, p in dated if p not in kept])

def notify(deleted):
    url = os.environ.get("BACKUP_WEBHOOK_URL")
    if not url:
        return False
    post(url, json={"text": f"pruned {len(deleted)} backup(s)"}, timeout=5)
    return True

def prune(directory: Path, keep: int = 7, apply: bool = False):
    _, delete = plan(directory, keep)
    if apply:
        for p in delete:
            p.unlink()
        notify(delete)
    return delete
```

**The tests** (`test_prune.py`):

```python
import datetime as dt
from unittest import mock

import pytest
import prune

def make(tmp_path, days):
    start = dt.date(2026, 11, 25)
    for i in range(days):
        (tmp_path / f"db-{start + dt.timedelta(days=i)}.sql.gz").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("not a backup")
    return tmp_path

@pytest.mark.parametrize("keep, expected_deleted", [(7, 20), (3, 24), (30, 0)])
def test_plan_counts(tmp_path, keep, expected_deleted):
    _, delete = prune.plan(make(tmp_path, 28), keep)       # 25 Nov .. 22 Dec, includes 1 Dec
    assert len(delete) == expected_deleted

def test_first_of_month_always_kept(tmp_path):
    keep, _ = prune.plan(make(tmp_path, 28), 3)
    assert tmp_path / "db-2026-12-01.sql.gz" in keep

def test_dry_run_deletes_nothing(tmp_path):
    make(tmp_path, 28)
    assert len(prune.prune(tmp_path, keep=7)) == 20
    assert len(list(tmp_path.glob("db-*.sql.gz"))) == 28

def test_apply_deletes_and_notifies(tmp_path, monkeypatch):
    make(tmp_path, 28)
    monkeypatch.setenv("BACKUP_WEBHOOK_URL", "https://hooks.example.com/T000")
    with mock.patch("prune.post", autospec=True) as fake_post:   # patch where it is looked up
        prune.prune(tmp_path, keep=7, apply=True)
    assert len(list(tmp_path.glob("db-*.sql.gz"))) == 8
    assert (tmp_path / "notes.txt").exists()
    fake_post.assert_called_once_with("https://hooks.example.com/T000",
                                      json={"text": "pruned 20 backup(s)"}, timeout=5)

def test_no_webhook_configured(monkeypatch):
    monkeypatch.delenv("BACKUP_WEBHOOK_URL", raising=False)
    assert prune.notify([]) is False
```

```text
$ pytest -q                      # real run, pytest 9.2.0, Python 3.12
.......                                                                  [100%]
7 passed in 0.06s
```

With `keep=7`, the 7 newest backups (16–22 December) plus 1 December are kept, so 20 of 28 are deleted.

**The pitfalls, demonstrated** (real run of a separate `test_pitfalls.py`, `pytest -rA --tb=line`):

| Test | Result | Lesson |
| --- | --- | --- |
| `mock.patch("requests.post")`, then `prune.notify()` | **FAILED**: `requests.exceptions.ConnectionError ... host='127.0.0.1', port=9` | Wrong place: the real `post` ran and tried the network |
| `autospec=True`, then `prune.post(url, jsno={...})` (typo) | PASSED | `requests.post` takes `**kwargs`, so autospec can't catch keyword typos |
| `create_autospec(Store, instance=True).uplaod(...)` | **FAILED**: `AttributeError: Mock object has no attribute 'uplaod'. Did you mean: 'upload'?` | Autospec catches misspelled methods |
| `mock.Mock().uplaod(...)` | PASSED | A plain `Mock` accepts anything, so the test proves nothing |
| autospecced `upload("only-one-arg")` | **FAILED**: `TypeError: missing a required argument: 'key'` | Autospec checks the argument count |

The first row is the dangerous one: in a real suite the webhook URL would point at the team channel, and the "test" would post to it.

## What changes if…

**Follow-up:** “The script now calls boto3 to delete S3 objects instead of local files. How do you test that?”

<details>
<summary>Answer</summary>

Keep the same split. `plan()` takes a list of keys and dates, so it needs no AWS at all. For the side-effect layer, there are three options, from cheapest to most realistic:
- **botocore's `Stubber`.** Queue the exact responses you expect, such as a `list_objects_v2` page and a `delete_objects` result. The stubber also checks the request parameters, and `assert_no_pending_responses()` proves every expected call happened.
- **A local emulator** such as LocalStack, for an integration test that exercises real requests.
- **A sandbox account**, only for a small end-to-end test, with its own bucket, a short lifecycle rule and no access to production.

Inject the client into the function (`prune(client, bucket, ...)`) rather than creating it inside, so tests can pass a stubbed one.

**Common mistake:** creating `boto3.client("s3")` inside the function and having tests run with whatever credentials the developer's shell has. One run with production credentials and a wrong bucket name deletes real data. Make tests fail closed: inject the client, and set fake credentials and a test endpoint in a fixture.

</details>

## Practice and references

**Exercise:** Add a test proving that `prune()` with `apply=True` but no `BACKUP_WEBHOOK_URL` still deletes the files and makes no HTTP call. Which fixtures and assertions do you use?

<details>
<summary>Answer key</summary>

```python
def test_apply_without_webhook(tmp_path, monkeypatch):
    make(tmp_path, 28)
    monkeypatch.delenv("BACKUP_WEBHOOK_URL", raising=False)
    with mock.patch("prune.post", autospec=True) as fake_post:
        prune.prune(tmp_path, keep=7, apply=True)
    assert len(list(tmp_path.glob("db-*.sql.gz"))) == 8
    fake_post.assert_not_called()
```

`tmp_path` gives a throwaway directory. `monkeypatch.delenv(..., raising=False)` removes the variable even if the developer's shell has it set, and puts it back afterwards. The patch on `prune.post` means that, even if the logic were wrong, no real request could go out. `assert_not_called()` proves the branch. Real run: the suite reports `8 passed`. It runs locally with no cost.

</details>

**References**

- Official: [unittest.mock](https://docs.python.org/3/library/unittest.mock.html) — Reading goal: read "Where to patch" and "Autospeccing".
- Official: [pytest: monkeypatch](https://docs.pytest.org/en/stable/how-to/monkeypatch.html) — Reading goal: change environment variables and attributes safely, with automatic undo.
- Official: [pytest: temporary directories](https://docs.pytest.org/en/stable/how-to/tmp_path.html) — Reading goal: use `tmp_path` for real file tests.
- Official: [pytest: parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html) — Reading goal: cover edge cases with one test function.
- Study: [unittest.mock getting started](https://docs.python.org/3/library/unittest.mock-examples.html) — Reading goal: work through patching examples, including `patch.object` and side effects.

**Related:** [P-030 retry with backoff and jitter](P-030-python-retry-with-exponential-backoff-and-jitter.md) · [P-031 boto3 unattached EBS report](P-031-python-boto3-report-unattached-ebs-volumes.md)
