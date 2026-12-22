# P-030 · Write a Python retry with exponential backoff and jitter

> “A nightly job calls a flaky internal API and fails a few times a week on 503s. A teammate's fix is `for i in range(10): try ... except: time.sleep(1)`. Review that, then write the retry you'd actually ship.”

**ID:** P-030 · **Band:** Practitioner · **Technology:** Python · **Style:** Hands-on · **Roles:** SRE, DevOps · **Domains:** Reliability, Performance · **Also:** AWS · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **Retry only what can succeed next time:** timeouts, connection errors, 429, 500, 502, 503 and 504. Never retry 400, 401, 403 or 404. A bare `except:` retries bugs too.
- **Capped exponential backoff with jitter.** The wait grows each attempt and has a ceiling. Randomness spreads clients out, so they don't all retry in the same instant.
- **Honour `Retry-After`** when the server sends it.
- **A limit on attempts and an overall deadline**, so retries can't add up to more than the job can afford.
- **Only idempotent operations**, or ones protected by an idempotency key. Logging each retry, and testing the policy without real sleeps.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“That loop has four problems.

The bare `except` retries everything, including a typo in the code or a 403, which will never succeed. The fixed one-second sleep means that if a hundred jobs hit the same outage, they all retry together every second and keep the service overloaded. Ten attempts with no deadline can stretch a run well past its window. And nothing is logged, so we can't see that retries are happening.

What I'd ship: retry only on connection errors, timeouts, and 429, 500, 502, 503 and 504. Anything else raises immediately. The wait is capped exponential backoff with full jitter: a random value between zero and `min(cap, base × 2^attempt)`. If the response has a `Retry-After` header, I wait at least that long. I'd cap it at about five attempts and an overall deadline. If the next wait would pass the deadline, I give up early with a clear error. Each retry is logged with the reason and the wait.

Before retrying anything that changes state, I'd check it's idempotent: a GET is fine, while a POST that creates something needs an idempotency key or no retry at all.

I'd make the random function and the sleep injectable, so the tests run in milliseconds. For simple cases I'd use urllib3's `Retry` on a Requests session instead of my own loop.”

</details>

## How it works and why

**Why backoff and jitter.** AWS's Builders' Library article on timeouts, retries and backoff explains that retries add load to a system that may already be struggling. Backing off gives it room to recover, and jitter adds randomness so retries from many clients don't arrive at the same moment. The AWS Architecture Blog post "Exponential Backoff and Jitter" compares the variants. It finds that no-jitter exponential backoff is the clear loser, doing more work and taking longer. "Full Jitter" and "Equal Jitter" cut the work substantially.

**The formulas** (from that post):

| Variant | Wait before retry *n* |
| --- | --- |
| Exponential, no jitter | `min(cap, base × 2^n)` |
| Full jitter | `random(0, min(cap, base × 2^n))` |
| Equal jitter | half the exponential value, plus `random(0, that half)` |

**What the AWS SDKs do.** The AWS SDKs and Tools reference describes the *standard* retry mode as the default. It uses exponential backoff with full jitter, a maximum of 3 attempts in total (one request and two retries), a 20-second cap on any single delay, and a retry quota, a token bucket that limits retries when many calls are failing. The page notes that this revised 2026 behaviour needs `AWS_NEW_RETRIES_2026=true` until it becomes the default. With boto3 you rarely need your own loop for AWS calls; you tune `retry_mode` and `max_attempts`.

**urllib3's `Retry`** (used by Requests through `HTTPAdapter`):
- It sleeps `backoff_factor × 2^(previous retries)`, capped by `backoff_max`.
- `backoff_jitter` only *adds* `random.uniform(0, backoff_jitter)` on top of that, so it is not full jitter.
- It respects `Retry-After` for the status codes it lists, by default.
- By default it retries only idempotent methods; `allowed_methods=None` retries any verb.
- `total=4` means four retries, so five attempts.

**Idempotency.** The Builders' Library notes that read-only APIs are typically idempotent, while creation APIs may not be. Some, such as EC2 `RunInstances`, take a client token so a retried call creates only one instance.

The diagram shows one attempt's decision path: success returns, a permanent error raises at once, and a retryable failure waits with jitter unless the attempt limit or the deadline says stop.

```mermaid
flowchart LR
  A["attempt n"] -->|"2xx"| OK["return response"]
  A -->|"400, 401, 403, 404"| P["raise at once"]
  A -->|"timeout, connection error,<br/>429, 5xx"| L{"attempts left and<br/>wait fits deadline?"}
  L -->|"no"| G["raise: gave up<br/>with last reason"]
  L -->|"yes"| W["wait = random(0, min(cap, base·2^n))<br/>at least Retry-After"]
  W -->|"log, sleep"| A
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef wait fill:#fef3c7,stroke:#d97706,color:#78350f
  class OK ok
  class P,G bad
  class A,L step
  class W wait
```

## Worked example

**The helper** (Python 3.12, Requests 2.32.3):

```python
import random
import time
import requests

RETRYABLE_STATUS = {429, 500, 502, 503, 504}

def get_with_retry(session, url, *, attempts=5, base=0.2, cap=5.0, deadline=15.0,
                   timeout=(3.05, 5), rng=random.random, sleep=time.sleep, log=print):
    """GET with capped exponential backoff and full jitter, inside an overall deadline."""
    start = time.monotonic()
    for attempt in range(attempts):
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code not in RETRYABLE_STATUS:
                r.raise_for_status()               # 2xx returns; other 4xx raise at once
                return r
            reason = f"HTTP {r.status_code}"
            retry_after = r.headers.get("Retry-After")
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            reason, retry_after = type(e).__name__, None
        if attempt == attempts - 1:
            break
        wait = rng() * min(cap, base * 2 ** attempt)          # full jitter
        if retry_after and retry_after.isdigit():
            wait = max(wait, float(retry_after))             # never retry sooner than asked
        if time.monotonic() - start + wait > deadline:
            log(f"giving up: next wait {wait:.2f}s would pass the {deadline}s deadline")
            break
        log(f"attempt {attempt + 1} failed ({reason}); retrying in {wait:.2f}s")
        sleep(wait)
    raise RuntimeError(f"{url}: failed after {attempt + 1} attempt(s): {reason}")
```

**Real runs** against a local test server. `/flaky` returns 503 twice, then 200. `/throttle` returns 429 with `Retry-After: 2` once. `/bad` returns 400. `/down` always returns 503.

```text
attempt 1 failed (HTTP 503); retrying in 0.05s
attempt 2 failed (HTTP 503); retrying in 0.22s
/flaky: 200 {'path': '/flaky', 'attempt': 3} in 0.27s

attempt 1 failed (HTTP 429); retrying in 2.00s
/throttle: 200 {'path': '/throttle', 'attempt': 2} in 2.01s

/bad: HTTPError: 400 Client Error: Bad Request for url: http://127.0.0.1:8941/bad (0.00s)

attempt 1 failed (HTTP 503); retrying in 0.12s
...
/down: RuntimeError: http://127.0.0.1:8941/down: failed after 5 attempt(s): HTTP 503 (0.46s)
```

With `base=1, cap=8, deadline=6` against `/down`, it stopped early (real run): `giving up: next wait 5.97s would pass the 6s deadline`, after 4 attempts.

**Why jitter matters** (an illustrative simulation, not a benchmark). A hundred clients hit a service at the same moment. It accepts 10 requests per 100 ms window and fails the rest. Each client retries with base 0.1 s and cap 10 s (fixed seed 42):

| Policy | Calls made | All 100 done after | Median client done |
| --- | --- | --- | --- |
| Immediate retry, no wait | stopped at 200,089 calls; only 10 clients ever finished | — | — |
| Exponential, no jitter | 550 | 32.70 s | 2.30 s |
| Equal jitter | 395 | 2.69 s | 0.56 s |
| Full jitter | 408 | 2.02 s | 0.48 s |

Without jitter, the clients that failed together wait the same time and collide again in every wave. Across seeds 1–3 the no-jitter result never changed (550 calls, 32.7 s), because there's no randomness; full jitter stayed near 410 calls and 2.1 s. The shape matches the AWS post's finding; the numbers belong to this toy model only.

## What changes if…

**Follow-up:** “The job calls the API from 50 parallel workers. Even with jitter, a long outage means every worker keeps retrying. What else would you add?”

<details>
<summary>Answer</summary>

Limit retries across the whole process, not just per call:
- **A retry budget or token bucket.** Allow retries only while, say, fewer than 10% of recent calls were retries. This is the same idea as the AWS SDKs' retry quota. During a real outage, calls then fail fast instead of multiplying the load.
- **A circuit breaker.** After many consecutive failures, stop calling for a cool-down period, then let a single probe through.
- **Retry at one layer only.** If the SDK, your helper and the job scheduler each make three attempts, one persistent failure becomes 3 × 3 × 3 = 27 calls.
- **Fewer workers when the API returns 429.** Throttling means you are sending too much, and more parallelism makes it worse.

**Common mistake:** adding retries to a non-idempotent call, such as a POST that creates a ticket or a payment, without an idempotency key. A timeout doesn't mean the request failed; it may have succeeded after you stopped waiting. The retry then creates a duplicate.

</details>

## Practice and references

**Exercise:** Write a unit test that proves `get_with_retry` gives up on `/down` after 5 attempts, and that the waits never exceed the cap, without any real sleeping or network. What do you inject, and what do you assert?

<details>
<summary>Answer key</summary>

Inject a fake session whose `get` always returns an object with `status_code = 503` and empty `headers`. Pass `rng=lambda: 1.0` (the worst case for full jitter), `sleep=waits.append` to record the waits instead of sleeping, and `log=lambda *_: None`. Then assert:
- `RuntimeError` is raised and its message contains `5 attempt(s)`;
- the session was called 5 times;
- `waits == [0.2, 0.4, 0.8, 1.6]` for `base=0.2`, `cap=5`, so 4 waits and every one `<= cap`.

With `cap=0.5`, assert the waits become `[0.2, 0.4, 0.5, 0.5]`. Both cases pass as `unittest` tests (real run, 2 tests in 0.000s). The test runs locally with no cost.

</details>

**References**

- Official: [Timeouts, retries and backoff with jitter (Amazon Builders' Library)](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/) — Reading goal: understand why retries add load, and the role of jitter, token buckets and idempotency.
- Official: [Exponential backoff and jitter (AWS Architecture Blog)](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/) — Reading goal: compare full, equal and decorrelated jitter.
- Official: [AWS SDKs and Tools: retry behavior](https://docs.aws.amazon.com/sdkref/latest/guide/feature-retry-behavior.html) — Reading goal: learn standard versus adaptive mode, max attempts and the retry quota.
- Official: [urllib3 Retry](https://urllib3.readthedocs.io/en/stable/reference/urllib3.util.html) — Reading goal: read the backoff formula, `backoff_jitter`, `allowed_methods` and `Retry-After` handling.
- Official: [Requests advanced usage: automatic retries](https://requests.readthedocs.io/en/latest/user/advanced/) — Reading goal: mount a `Retry` on a session with `HTTPAdapter`.
- Study: [Google SRE book: Addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/) — Reading goal: see how retries amplify overload and why retry budgets help.

**Related:** [F-031 call an HTTP API safely](../01-foundations/F-031-python-call-an-http-api-safely.md)
