# P-033 · The GIL: threads, asyncio or processes in Python?

> “One script checks the health endpoints of 2,000 services. Another compresses and hashes 500 log files. Both are slow. For each one, would you use threads, asyncio or multiple processes, and why?”

**ID:** P-033 · **Band:** Practitioner · **Technology:** Python · **Style:** Concept · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Performance, Architecture · **Verified:** 2026-12-22

[← Practitioner index](README.md)

## What I’m listening for

- **Classify the work first.** I/O-bound work mostly waits on the network or disk; CPU-bound work keeps a core busy running Python code.
- **The global interpreter lock (GIL):** in standard CPython, only one thread at a time runs Python bytecode. Threads don't speed up CPU-bound Python, but they do help I/O-bound work, because the GIL is released while waiting.
- **For I/O-bound work, threads or asyncio, always with a concurrency limit.** asyncio scales to many more concurrent waits, but needs async libraries and must never call blocking code directly.
- **For CPU-bound work, processes** (`ProcessPoolExecutor`). Arguments and results must be picklable, and each worker starts its own interpreter.
- **Current status:** a free-threaded build without the GIL arrived in Python 3.13 as experimental, and is officially supported but optional from 3.14. You check your libraries before relying on it.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd classify each job.

The health checks are I/O-bound: each request spends almost all its time waiting for the network. In standard CPython the GIL only lets one thread run Python code at a time, but a thread waiting on a socket releases it, so threads overlap the waiting well. For 2,000 endpoints I'd use either a `ThreadPoolExecutor` with, say, 50 workers, or asyncio with a semaphore limiting how many run at once. asyncio is lighter per task and scales to thousands of concurrent waits, but every call in the path has to be async; one blocking call stalls the whole loop. I'd choose threads if the code already uses Requests, and asyncio for a new tool that needs very high concurrency.

The log files are CPU-bound if the work is in Python. Threads won't help there, because of the GIL, so I'd use a `ProcessPoolExecutor` with about one worker per core. Each worker is a separate interpreter with its own GIL. The costs are startup time, memory per process, and arguments and results that must be picklable. Passing file paths rather than file contents keeps that cheap. One caveat: if the heavy part runs in C code that releases the GIL, as `hashlib` does for large inputs, threads might be enough. I'd measure.

On the GIL itself: Python 3.13 introduced an experimental free-threaded build without it, and since 3.14 that build is officially supported but still optional. I'd only rely on it after checking that our C extensions support it.”

</details>

## How it works and why

**The GIL.** The Python glossary says that with the GIL enabled, only one thread per interpreter runs Python bytecode at a time, so threads in the same interpreter don't speed up CPU-bound Python code. Blocking I/O releases the GIL, so other threads run while one waits.

**Choosing a model.**

| Work | Best fit | Why | Watch out for |
| --- | --- | --- | --- |
| Many network calls with a blocking library (Requests, boto3) | `ThreadPoolExecutor` | Waiting releases the GIL; no code rewrite | Memory per thread; set `max_workers` |
| Very many concurrent network calls, new code | asyncio + a semaphore | One thread, cheap tasks | Every call must be async; blocking calls stall the loop |
| CPU-heavy pure Python | `ProcessPoolExecutor` | One interpreter and GIL per process | Pickling, startup cost, memory |
| CPU-heavy work in C that releases the GIL | Threads may be enough | The C code runs outside the GIL | Measure; not every library releases it |

**asyncio and blocking code.** The asyncio developer guide says blocking code, whether CPU-bound or I/O-bound, should not be called directly from the event loop thread. A one-second calculation delays every other task by one second. Use `asyncio.to_thread()` or `loop.run_in_executor()` to move it off the loop.

**Processes.** The `concurrent.futures` docs say `ProcessPoolExecutor` uses `multiprocessing` to side-step the GIL. That means only picklable objects can be executed and returned, and the `__main__` module must be importable by the workers. Guard the entry point with `if __name__ == "__main__":`.

**Free threading.** The free-threading HOWTO says that starting with 3.13, CPython has an optional build in which the GIL is disabled. PEP 703 made the GIL optional. PEP 779 (Final, Python 3.14) moves that build to phase II: officially supported, but still optional and not the default. C extensions must declare support, or the interpreter may re-enable the GIL. Plan for it, but don't assume it's in use.

The diagram is the decision path: classify the work, then pick the model and its limit.

```mermaid
flowchart LR
  Q{"What does the<br/>work spend time on?"} -->|"waiting on network or disk"| IO{"Async libraries<br/>available?"}
  Q -->|"running Python code"| CPU["ProcessPoolExecutor<br/>about one worker per core"]
  Q -->|"C code that releases the GIL"| M["Threads may work:<br/>measure"]
  IO -->|"yes, very high concurrency"| A["asyncio + Semaphore(limit)"]
  IO -->|"no, Requests or boto3"| T["ThreadPoolExecutor(max_workers)"]
  classDef q fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef io fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef cpu fill:#fef3c7,stroke:#d97706,color:#78350f
  class Q,IO q
  class A,T io
  class CPU,M cpu
```

## Worked example

**Real measurements** on a 16-core Linux machine with standard CPython 3.12 (GIL enabled). Each figure is from one run; a repeat run differed by under 0.02 s for the CPU rows.

```python
def cpu(n=3_000_000):
    return sum(i * i for i in range(n))        # pure Python: holds the GIL

def fetch(_=None):                             # blocking HTTP: releases the GIL while waiting
    with urllib.request.urlopen("http://127.0.0.1:8951/", timeout=10) as r:
        return r.read()
```

The asyncio version opens raw connections with `asyncio.open_connection`, limited by an `asyncio.Semaphore`. The local test server waits 0.2 s before each response.

| Task | Method | Time |
| --- | --- | --- |
| 8 × CPU-bound `cpu()` | sequential | 0.74 s |
| | `ThreadPoolExecutor(8)` | 0.74 s: no gain, because of the GIL |
| | `ProcessPoolExecutor(8)` | 0.15 s |
| 100 × HTTP request (0.2 s wait each) | sequential | 20.25 s |
| | `ThreadPoolExecutor(20)` | 1.04 s |
| | asyncio, `Semaphore(20)` | 1.04 s |
| | asyncio, `Semaphore(100)` | 0.26 s |

With the same limit of 20, threads and asyncio take the same time: the limit, not the model, sets the speed for I/O-bound work. The process pool's gain is limited by startup cost and by the work being short.

**A blocking call inside asyncio** (real run, 10 concurrent tasks):

```python
async def bad():     time.sleep(0.2)                        # blocks the event loop
async def good():    await asyncio.sleep(0.2)
async def offload(): await asyncio.to_thread(time.sleep, 0.2)
```

```text
bad      10 tasks: 2.00 s
good     10 tasks: 0.20 s
offload  10 tasks: 0.21 s
```

`bad` runs the tasks one after another, because each `time.sleep` holds the only thread. The same happens if you call `requests.get` inside a coroutine.

## What changes if…

**Follow-up:** “You switch the health checker to asyncio with no limit and fire all 2,000 requests at once. What goes wrong?”

<details>
<summary>Answer</summary>

Several things, none of them about Python's speed:
- **File descriptors:** each open socket uses one. systemd's documented default for services is a soft limit of 1,024 (`DefaultLimitNOFILE=1024:524288`); shells and containers vary, so check with `ulimit -n`. Past the limit, connections fail with "Too many open files".
- **The targets and the network:** 2,000 simultaneous connections can trip rate limits, fill connection-tracking tables on NAT gateways or firewalls, or look like an attack.
- **Your own timeouts:** with everything queued at once, requests time out waiting for local resources. The checker then reports healthy services as down.

Use an `asyncio.Semaphore` (or a connection-pool limit in the HTTP client) set to a deliberate number, such as 50 to 200. Add per-request timeouts, and spread the checks over time if they run continuously.

**Common mistake:** believing asyncio makes code "faster". It lets one thread wait on many things at once. With no limit it overloads something else, and with a blocking call inside, it's slower than plain threads.

</details>

## Practice and references

**Exercise:** You have a function that computes the SHA-256 of a 1 GB file using `hashlib`, reading 1 MiB chunks. You need to hash 16 files on a 16-core machine. Predict whether a `ThreadPoolExecutor(16)` will be much faster than sequential. Then explain how you'd check.

<details>
<summary>Answer key</summary>

It probably will be faster, unlike the pure-Python `cpu()` example. The `hashlib` documentation says the GIL is released, so other threads can run, while hashing data larger than 2047 bytes at once, during computation. Each 1 MiB `update()` call runs in C without the GIL, and reading the file releases it too. The likely limit is disk throughput, not the GIL.

To check, time sequential runs against `ThreadPoolExecutor(16)` and `ProcessPoolExecutor(16)` on the real files, and watch CPU per core (for example with `top` and its per-core view) and disk throughput (with `iostat`). If threads reach many cores at 100%, the GIL isn't the bottleneck. If the disk is saturated, neither model will help much.

A scaled-down real run, 16 files of 64 MiB each on the same 16-core machine (already in the page cache, so the disk wasn't involved), gave: sequential 0.68 s, `ThreadPoolExecutor(16)` 0.12 s, `ProcessPoolExecutor(16)` 0.13 s. Threads matched processes because `hashlib` released the GIL. On cold files from disk, expect the disk to set the limit instead.

This needs only local files and has no cost.

</details>

**References**

- Official: [Python glossary: global interpreter lock](https://docs.python.org/3/glossary.html) — Reading goal: read the exact definition and why threads don't speed up CPU-bound Python.
- Official: [Python support for free threading](https://docs.python.org/3/howto/free-threading-python.html) — Reading goal: learn how to identify a free-threaded build and its limitations.
- Official: [PEP 779 – supported status for free-threaded Python](https://peps.python.org/pep-0779/) — Reading goal: see what phase II means for 3.14.
- Official: [concurrent.futures](https://docs.python.org/3/library/concurrent.futures.html) — Reading goal: compare `ThreadPoolExecutor` and `ProcessPoolExecutor`, including pickling requirements.
- Official: [Developing with asyncio](https://docs.python.org/3/library/asyncio-dev.html) — Reading goal: read "Running Blocking Code".
- Official: [systemd-system.conf](https://www.freedesktop.org/software/systemd/man/latest/systemd-system.conf.html) — Reading goal: find the default open-file limit for services.
- Study: [Python hashlib](https://docs.python.org/3/library/hashlib.html) — Reading goal: find the note on releasing the GIL for large inputs.

**Related:** [P-030 retry with backoff and jitter](P-030-python-retry-with-exponential-backoff-and-jitter.md)
