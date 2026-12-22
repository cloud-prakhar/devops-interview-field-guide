# S-030 · Bounded concurrency in asyncio: 200,000 checks without falling over

> “Your asyncio tool checks 200,000 endpoints nightly. It uses `gather()` with a semaphore of 100. It's using a lot of memory, and when one host resets the connection, the whole run aborts. Redesign the concurrency.”

**ID:** S-030 · **Band:** Senior · **Technology:** Python · **Style:** Hands-on · **Roles:** SRE, Cloud Platform · **Domains:** Performance, Reliability · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- **A semaphore limits work in flight, not objects in memory.** `gather()` over 200,000 coroutines creates 200,000 tasks up front, and most of them just wait on the semaphore.
- **A fixed worker pool reading a bounded `asyncio.Queue`** keeps memory flat. The bounded queue gives back-pressure: the producer pauses when the queue is full.
- **Know TaskGroup's semantics.** The first exception cancels the rest of the group. That's right for all-or-nothing work and wrong for independent checks.
- **Isolate failures per item:** catch expected errors per item, record an outcome, and put a per-item `asyncio.timeout()` on each one so a hung host can't stall a worker.
- **Clean shutdown:** `queue.join()`, then cancel the workers. Plus a whole-run deadline, and metrics on outcomes.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“There are two separate problems: memory and failure handling.

On memory: the semaphore limits how many checks run at once, but `gather()` still creates a task for every endpoint immediately. So we hold 200,000 task objects, and their coroutines, most of them parked on the semaphore. I'd switch to a worker pool: start 100 worker tasks, have a producer push endpoints into an `asyncio.Queue` with a max size of, say, 1,000, and let each worker loop on `queue.get()`. When the queue is full, `put()` waits, so the producer can never run ahead. Memory then depends on the limit and the queue size, not on the number of endpoints. In my test, that took peak memory from 311 MB to 20 MB for 200,000 items.

On failures: a TaskGroup, or `gather` without `return_exceptions`, treats the first exception as fatal for the group. A TaskGroup cancels all the remaining tasks. That's right when the tasks are parts of one operation. These checks are independent, so each worker wraps its item in a try block. It records `ok`, `error` or `timeout` per endpoint, and catches only the expected exceptions: connection errors, timeouts and HTTP errors. A real bug in our own code should still fail loudly.

Each item gets `async with asyncio.timeout(5)`, so a host that accepts the connection and never answers costs one worker five seconds, not the whole night. The run also has an overall deadline. At the end I'd `await queue.join()`, cancel the workers, and publish counts per outcome, so a jump in timeouts is visible.”

</details>

## How it works and why

**Why `gather` plus a semaphore uses memory.** `asyncio.gather(*(bounded(i) for i in range(N)))` turns every coroutine into a task immediately. Each task holds its coroutine frame and its eventual result. The semaphore only decides how many get past `async with sem`, so memory grows with N.

**Worker pool with back-pressure.**
- `asyncio.Queue(maxsize=M)`: `await q.put(x)` waits while the queue is full, so the producer runs only as fast as the workers.
- The workers loop on `await q.get()`, do the work, and call `q.task_done()` in a `finally` block.
- `await q.join()` returns when every item put into the queue has been marked done. The docs describe the unfinished-task count rising on `put()` and falling on `task_done()`.
- Then cancel the workers, which are blocked on `get()`.

**TaskGroup semantics.** The asyncio docs say the first time any task in a group fails with an exception other than `CancelledError`, the remaining tasks in the group are cancelled. The errors are then raised together as an `ExceptionGroup`, which you handle with `except*`. TaskGroup also keeps strong references to its tasks; the docs warn that bare `create_task()` results need a reference kept, or they can be garbage-collected mid-flight.

**Timeouts.** `asyncio.timeout(seconds)` cancels the code inside the block when the deadline passes, and converts the `CancelledError` into a `TimeoutError` you can catch.

| Choice | Memory | One item fails | One item hangs |
| --- | --- | --- | --- |
| `gather` + semaphore, no `return_exceptions` | Grows with N | Raised to the caller, other tasks keep running unobserved | Holds a slot forever |
| TaskGroup, no per-item handling | Grows with N | Whole group cancelled | Holds a slot forever |
| Worker pool + bounded queue + per-item try and timeout | Flat | Recorded as `error` | Recorded as `timeout` after T seconds |

The diagram shows the redesigned flow: the producer is throttled by the bounded queue, a fixed set of workers pulls from it, and each item ends as a recorded outcome rather than an exception that escapes.

```mermaid
flowchart LR
  P["producer:<br/>200,000 endpoints"] -->|"await put()<br/>waits when full"| Q["asyncio.Queue<br/>maxsize 1,000"]
  Q -->|"get()"| W1["worker 1"]
  Q -->|"get()"| W2["worker ..."]
  Q -->|"get()"| W3["worker 100"]
  W1 -->|"asyncio.timeout(5)<br/>try / except"| R["outcomes:<br/>ok, error, timeout"]
  W2 --> R
  W3 --> R
  R -->|"counts per run"| M["metrics and report"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef q fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef w fill:#dcfce7,stroke:#15803d,color:#14532d
  class P,M src
  class Q q
  class W1,W2,W3,R w
```

## Worked example

**Memory: gather-all against a worker pool** (real runs, Python 3.12, each item is `await asyncio.sleep(0.001)` standing in for one network call, limit 100, peak RSS from `resource.getrusage`):

```python
async def all_tasks_with_semaphore():
    sem = asyncio.Semaphore(LIMIT)
    async def bounded(i):
        async with sem:
            return await work(i)
    results = await asyncio.gather(*(bounded(i) for i in range(N)))
    return len(results)

async def worker_pool():
    q = asyncio.Queue(maxsize=LIMIT * 10)
    done = 0
    async def worker():
        nonlocal done
        while True:
            i = await q.get()
            try:
                await work(i); done += 1
            finally:
                q.task_done()
    async with asyncio.TaskGroup() as tg:
        workers = [tg.create_task(worker()) for _ in range(LIMIT)]
        for i in range(N):                     # producer waits when the queue is full
            await q.put(i)
        await q.join()
        for w in workers:
            w.cancel()
    return done
```

```text
gather  items=200000 time=5.2s peak_rss=311 MB
pool    items=200000 time=3.4s peak_rss=20 MB
```

A second run gave the same figures to within 0.1 s. Both process every item with at most 100 in flight; only the pool keeps memory flat.

**Failures: one bad item, one hung item** (real run). Twenty checks finish at staggered times; item 3 raises `ConnectionError` and item 7 never answers.

```text
naive TaskGroup
  TaskGroup raised: ['item 3: connection reset']
  completed before cancellation: 3 of 20
  took 0.15s
isolated + timeout
  outcome counts: {'ok': 18, 'error': 1, 'timeout': 1}
  item 3: ('error', 'item 3: connection reset')  item 7: ('timeout', None)
  took 2.40s
```

The isolated version wraps each item like this:

```python
async with sem:
    try:
        async with asyncio.timeout(per_item):
            results[i] = ("ok", await check(i))
    except TimeoutError:
        results[i] = ("timeout", None)
    except (ConnectionError, OSError) as e:
        results[i] = ("error", str(e))
```

One reset host cost the naive run 16 of its 20 results. With per-item handling, it's one `error` row.

## What changes if…

**Follow-up:** “The endpoints belong to 300 teams, and some teams have only two or three hosts behind a small load balancer. A global limit of 100 still overloads them. What do you change?”

<details>
<summary>Answer</summary>

Add a second, per-destination limit:
- **A semaphore per host or team**, held in a dictionary (`defaultdict(lambda: asyncio.Semaphore(4))`). A worker takes the global slot, then the per-host one, so no single destination ever sees more than four checks at once.
- **Order the work to spread load.** Interleave endpoints from different teams in the queue, rather than sorting by team. That way workers don't all pile onto one host's semaphore while others sit idle.
- **Rate limits where needed**, such as a token bucket per destination, if teams publish a request rate rather than a concurrency limit.
- **Back off on 429 and 503** per destination, and record it, so the report shows which teams were throttling.

Also cap connections in the HTTP client itself; many async clients have both total and per-host connection limits. Then the protection holds even if someone bypasses the semaphores.

**Common mistake:** raising the global limit to make the run faster, without per-destination limits. The run finishes sooner, and the smallest services take the hit, sometimes enough to page their on-call engineers at 2 a.m. for a "health check" outage.

</details>

## Practice and references

**Exercise:** In the worker pool, what happens if a worker raises an exception you didn't catch, for example a `KeyError` from a bug in your result handling? Trace it through `task_done()`, `q.join()` and the TaskGroup. Is the run stuck, aborted or silently incomplete?

<details>
<summary>Answer key</summary>

Because `task_done()` is in a `finally` block, the item is still marked done, so `q.join()` can't deadlock on it. The worker task, though, ends with the `KeyError`. The TaskGroup sees a child fail with something other than `CancelledError`. It cancels the other workers and the body of the `async with` block (which is blocked on `put()` or `join()`), then raises an `ExceptionGroup` containing the `KeyError`. So the run **aborts loudly**, which is what you want for a bug in your own code.

Without the `finally`, the failed item would never be marked done. But the TaskGroup would still abort the run, because the worker raised; the `finally` matters most when you handle errors in the worker without re-raising. If you instead created workers with bare `create_task()` and nothing awaited them, a crashed worker would vanish, the pool would shrink, and `q.join()` could wait forever once every worker had died. That's one reason to prefer TaskGroup.

A real run with 5 workers, 1,000 items and a deliberate `KeyError` on item 50 printed `aborted with KeyError('missing') after 54 items`, caught with `except* KeyError`. It didn't hang. This matches the documented semantics of `Queue.task_done()`, `Queue.join()` and TaskGroup. It runs locally with no cost.

</details>

**References**

- Official: [Coroutines and tasks](https://docs.python.org/3/library/asyncio-task.html) — Reading goal: read TaskGroup's cancellation rule, `asyncio.timeout()` and the warning about keeping task references.
- Official: [asyncio queues](https://docs.python.org/3/library/asyncio-queue.html) — Reading goal: understand `maxsize`, `task_done()` and `join()`.
- Official: [asyncio synchronization primitives](https://docs.python.org/3/library/asyncio-sync.html) — Reading goal: see what `Semaphore` does and doesn't limit.
- Official: [Exception groups and except*](https://docs.python.org/3/tutorial/errors.html) — Reading goal: handle the `ExceptionGroup` a TaskGroup raises.
- Study: [Developing with asyncio](https://docs.python.org/3/library/asyncio-dev.html) — Reading goal: use debug mode to find slow callbacks and never-awaited coroutines.

**Related:** [P-033 GIL, threads, asyncio or processes](../02-practitioner/P-033-python-gil-threads-asyncio-processes.md) · [P-030 retry with backoff and jitter](../02-practitioner/P-030-python-retry-with-exponential-backoff-and-jitter.md)
