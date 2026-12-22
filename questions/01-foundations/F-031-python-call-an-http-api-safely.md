# F-031 · Call an HTTP API safely from a Python script

> “Your script calls an internal status API with `requests.get(url).json()`. Last night it hung for an hour and blocked the deploy job. What's wrong with that line, and how would you rewrite it?”

**ID:** F-031 · **Band:** Foundations · **Technology:** Python · **Style:** Hands-on · **Roles:** DevOps, SRE, Cloud Platform · **Domains:** Reliability, Networking · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Requests has no timeout by default**, so a server that accepts the connection and never answers can block the script indefinitely. You always pass `timeout=`.
- You know the **two timeouts**: connect (reach the server) and read (wait between bytes). You also know that the **read timeout is not a total deadline**.
- **Check the status before using the body.** A 500 with an error message is still a response; `raise_for_status()` turns 4xx and 5xx into an exception.
- **Don't assume the body is JSON.** Check the Content-Type, and handle a decode error: a proxy's HTML maintenance page often arrives with status 200.
- **Catch specific exceptions** and turn them into one clear error. Use a `Session` for repeated calls, and never log tokens or full headers.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“That line has three problems.

First, there's no timeout. Requests waits forever by default, so a server that accepts the connection but never responds hangs the script. That's what blocked the job. I'd pass `timeout=(3.05, 10)`: about three seconds to connect, ten seconds of silence allowed while reading.

Second, it never checks the status. If the API returns a 500, `.json()` may parse the error body and the script carries on with the wrong data. I'd call `raise_for_status()` first.

Third, it assumes JSON. If a load balancer returns an HTML error page, `.json()` raises a decode error with a confusing traceback. I'd check the Content-Type and catch `JSONDecodeError`.

I'd wrap it in a small function that catches `Timeout`, `HTTPError` and `ConnectionError` and raises one `ApiError` with a short message. The caller then decides whether to retry or fail.

One more thing: the read timeout is per wait, not for the whole download. A server that trickles a byte every couple of seconds never trips it. So for a hard cap, I'd also put a timeout on the job itself, like `timeout-minutes` in CI or the `timeout` command.”

</details>

## How it works and why

**No timeout by default.** The Requests quickstart says nearly all production code should pass `timeout` in nearly all requests, because without it a program can hang indefinitely. The advanced guide says requests don't time out unless a timeout is set explicitly.

**Two numbers.** `timeout=(connect, read)`:
- **Connect** is how long to wait for the TCP connection, the `connect()` call on the socket. The docs suggest a value slightly larger than a multiple of 3 seconds, because 3 seconds is the default TCP packet retransmission window. That's why you often see `3.05`.
- **Read** is how long to wait for the server to send a byte, once connected. It is not a limit on the whole response. The docs say an exception is raised only if no bytes have been received for that many seconds.

**Status and body checks.**

| Check | What it catches |
| --- | --- |
| `r.raise_for_status()` | 4xx and 5xx responses, raised as `HTTPError` |
| `Content-Type` starts with `application/json` | Proxy or maintenance pages served as `text/html` with status 200 |
| `except JSONDecodeError` | Bodies that claim to be JSON but aren't |

**Exceptions to catch.** `Timeout` covers both `ConnectTimeout` and `ReadTimeout`. `ConnectTimeout` is also a subclass of `ConnectionError`, so catch `Timeout` first if you want to tell them apart. `ConnectionError` also covers DNS failures and refused connections.

**`Session`.** A session reuses connections through urllib3's connection pool, which is faster when you make several calls to the same host. It also lets you set headers once, such as `User-Agent` or `Authorization`. Keep tokens out of log lines and exception messages: log the URL and status, not the headers.

The diagram shows each check in order, and which exception each failure becomes.

```mermaid
flowchart LR
  A["session.get(url,<br/>timeout=(3.05, 10))"] -->|"no TCP connect in 3.05 s"| CT["ConnectTimeout"]
  A -->|"connected, then 10 s of silence"| RT["ReadTimeout"]
  A -->|"response"| S{"status 2xx?"}
  S -->|"4xx or 5xx"| HE["HTTPError"]
  S -->|"yes"| C{"Content-Type<br/>JSON?"}
  C -->|"text/html"| NJ["ApiError: not JSON"]
  C -->|"yes"| J["r.json()"]
  CT -->|"wrapped"| E["ApiError to the caller"]
  RT -->|"wrapped"| E
  HE -->|"wrapped"| E
  NJ --> E
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef step fill:#dbeafe,stroke:#2563eb,color:#172554
  class A,S,C step
  class J ok
  class CT,RT,HE,NJ,E bad
```

## Worked example

**The function** (Python 3.12, Requests 2.32.3):

```python
import sys
import requests

class ApiError(Exception):
    """One error type for callers, with a message that is safe to log."""

def get_json(session, url, *, timeout=(3.05, 10)):
    """GET a JSON document: connect and read timeouts, status and content checks."""
    try:
        r = session.get(url, timeout=timeout)
        r.raise_for_status()                          # 4xx or 5xx -> HTTPError
    except requests.exceptions.Timeout as e:          # ConnectTimeout or ReadTimeout
        raise ApiError(f"{url}: {type(e).__name__}") from e
    except requests.exceptions.HTTPError as e:
        raise ApiError(f"{url}: HTTP {e.response.status_code}") from e
    except requests.exceptions.ConnectionError as e:  # DNS failure, refused, reset
        raise ApiError(f"{url}: connection failed") from e

    ctype = r.headers.get("Content-Type", "")
    if not ctype.startswith("application/json"):
        raise ApiError(f"{url}: expected JSON, got {ctype!r}")
    try:
        return r.json()
    except requests.exceptions.JSONDecodeError as e:
        raise ApiError(f"{url}: invalid JSON") from e

if __name__ == "__main__":
    base = sys.argv[1]
    with requests.Session() as s:                     # reuses connections
        s.headers["User-Agent"] = "status-check/1.0"
        for path in sys.argv[2:]:
            try:
                print(path, get_json(s, base + path, timeout=(3.05, 5)))
            except ApiError as e:
                print(path, "ApiError:", e)
```

**Real runs** against a small local test server. `/slow` sleeps for 30 seconds before answering, `/500` returns an error, and `/html` returns an HTML page with status 200:

```text
$ /usr/bin/time -f "total %e s" python3 safe_get.py http://127.0.0.1:8931 /ok /500 /html /slow
/ok {'status': 'green', 'version': '1.4.2'}
/500 ApiError: http://127.0.0.1:8931/500: HTTP 500
/html ApiError: http://127.0.0.1:8931/html: expected JSON, got 'text/html'
/slow ApiError: http://127.0.0.1:8931/slow: ReadTimeout
total 5.12 s

$ python3 safe_get.py http://127.0.0.1:8999 /ok          # nothing listening
/ok ApiError: http://127.0.0.1:8999/ok: connection failed
$ python3 safe_get.py http://203.0.113.1 /ok             # documentation address, no reply
/ok ApiError: http://203.0.113.1/ok: ConnectTimeout
$ python3 safe_get.py http://no-such-host.invalid /ok
/ok ApiError: http://no-such-host.invalid/ok: connection failed
```

**The original line, for comparison** (real run): `requests.get(url_of_slow_endpoint)` with no timeout was still waiting when the `timeout 8` command killed it, with exit code 124.

**The read timeout is not a deadline** (real run): an endpoint that sends one byte every 2 seconds, out of 100, was still downloading after 60 seconds with `timeout=5`. Every gap was under 5 seconds, so the read timeout never fired. Trying to enforce a deadline inside `iter_content()` didn't help either. With a chunk size of 8192, or `None`, the read blocked until the body was complete, so the deadline check never ran. A hard cap has to come from outside the call.

## What changes if…

**Follow-up:** “The API sometimes returns 503 for a few seconds during its own deploys. Should `get_json` retry?”

<details>
<summary>Answer</summary>

Yes, but carefully, and preferably in one place:
- **Retry only what can succeed on a second try:** timeouts, connection errors, 502, 503, 504 and 429. Don't retry 400, 401, 403 or 404; they will fail the same way.
- **Retry only idempotent requests**, such as GET, unless the API supports an idempotency key.
- **Back off exponentially, with jitter, and cap the attempts**: for example three tries over about ten seconds. Honour `Retry-After` when the server sends it.
- **Keep an overall deadline**, so the retries can't add up to more than the job can afford.

With Requests, you can mount an `HTTPAdapter` with a urllib3 `Retry` object, setting `status_forcelist`, `backoff_factor` and `allowed_methods`, rather than writing your own loop.

**Common mistake:** wrapping the whole call in `while True: try ... except: continue`. It retries forever, retries errors that will never succeed, and hammers an API that is already struggling. Many simultaneous clients doing the same thing can keep it down.

</details>

## Practice and references

**Exercise:** Without a network, prove two things about `requests` on your machine. First, that `ConnectTimeout` is caught by `except requests.exceptions.ConnectionError`. Second, which exception a plain-text 200 response raises when you call `.json()`.

<details>
<summary>Answer key</summary>

```python
import requests
print(issubclass(requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError))  # True
print(issubclass(requests.exceptions.ConnectTimeout, requests.exceptions.Timeout))          # True
```

Both print `True` (real run, Requests 2.32.3). That is why the function catches `Timeout` before `ConnectionError`; in the other order, connect timeouts would be reported as "connection failed".

For the second part, serve a file with `python3 -m http.server` and call `.json()` on a text or HTML file. It raises `requests.exceptions.JSONDecodeError` (real run, on a `text/plain` 200 response). That class also inherits from `ValueError`, so older code catching `ValueError` still works. Which JSON library's error it wraps depends on the environment: on the test machine `simplejson` was installed, so the parent was `simplejson.errors.JSONDecodeError`, not `json.JSONDecodeError`. Catch the Requests class, not a library-specific one.

It runs locally with no cost.

</details>

**References**

- Official: [Requests quickstart: timeouts and errors](https://requests.readthedocs.io/en/latest/user/quickstart/) — Reading goal: read why production code should always pass `timeout`, and what `raise_for_status()` does.
- Official: [Requests advanced usage: timeouts and sessions](https://requests.readthedocs.io/en/latest/user/advanced/) — Reading goal: understand connect versus read timeouts and why the connect value is just over 3 seconds.
- Official: [Requests developer interface](https://requests.readthedocs.io/en/latest/api/) — Reading goal: look up the exception classes and `iter_content`.
- Study: [Python json module](https://docs.python.org/3/library/json.html) — Reading goal: see how `JSONDecodeError` reports where the parse failed.

**Related:** [F-022 debug a URL with dig and curl](F-022-debug-a-url-with-dig-and-curl.md) · [F-030 parse an access log](F-030-python-parse-an-access-log-for-errors-per-path.md)
