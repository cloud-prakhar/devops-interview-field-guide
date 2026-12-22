# F-030 · Parse an access log in Python: 5xx errors per path

> “Users say checkout is failing. You have the nginx access logs, some of them gzipped. Write a small Python script that tells you which paths return the most 5xx errors.”

**ID:** F-030 · **Band:** Foundations · **Technology:** Python · **Style:** Hands-on · **Roles:** DevOps, SRE · **Domains:** Reliability, Performance · **Also:** Linux · **Verified:** 2026-12-22

[← Foundations index](README.md)

## What I’m listening for

- **Know the log format before you parse it.** nginx's default `combined` format puts the client address, time, quoted request line, status and bytes in a fixed order.
- **Stream the file line by line** instead of reading it all into memory, and open `.gz` files in text mode with the `gzip` module.
- **A compiled regular expression with named groups**, plus a `Counter` for each metric. Strip the query string so `/api/orders?id=1` and `/api/orders?id=2` count as one path.
- **Count lines that don't parse and report them.** A silent skip hides a format change; a crash on the first odd line hides everything else.
- **Show the error rate as well as the count**, because a busy path naturally has more errors than a quiet one.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“First I'd check the log format. If it's nginx's default `combined` format, each line is the client address, two identity fields, the time in square brackets, the request line in quotes, then the status code and the bytes sent.

I'd write one regular expression with named groups for method, target and status, and compile it once. Then I'd loop over the file one line at a time. Logs can be gigabytes, and iterating over the file object keeps memory flat. For rotated files ending in `.gz`, I'd open them with `gzip.open` in `'rt'` mode, so the rest of the code sees text lines either way.

For every line that matches, I'd cut the query string off the target and count the path in a `total` counter. If the status starts with 5, I'd count it in an `errors` counter too. At the end I'd print `errors.most_common(10)`, each with its total and the error rate.

Lines that don't match, like garbage from a TLS handshake sent to the plain-HTTP port, I'd count and report on standard error. I wouldn't silently drop them or let them crash the script.

If it's a one-off, `awk` would also work. I'd use Python once I need gzip, rates, several files or something a teammate can rerun.”

</details>

## How it works and why

**The format.** nginx's documentation defines the predefined `combined` format as:

```text
'$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"'
```

`$request` is the whole request line, such as `GET /api/orders?id=1 HTTP/1.1`, so the path and the query string arrive together. With the default escaping, nginx writes `"`, `\` and non-printable characters as `\xXX`. That is why a TLS handshake sent to port 80 shows up as `"\x16\x03\x01"` instead of a method and a path. Always confirm the real `log_format` in the server config: many teams add the request time or the upstream address.

**Each piece of the script.**

| Piece | Why |
| --- | --- |
| `for line in fh:` | Reads one line at a time. Memory stays flat whatever the file size. |
| `gzip.open(path, "rt", ...)` | Text mode returns `str` lines, so plain and rotated files share one code path. |
| `re.compile(...)` with `(?P<name>...)` | Compiled once; named groups (`m["status"]`) are clearer than numbered ones. |
| `errors="replace"` | One bad byte doesn't stop the run with a `UnicodeDecodeError`. |
| `collections.Counter` | Counts without key checks; `most_common(n)` returns the top n, highest first. |
| `target.split("?", 1)[0]` | Groups requests by path, not by every unique query string. |
| Skipped-line count on stderr | Shows when the format changed, without mixing into the report on stdout. |

**Rate as well as count.** If `/api/search` has 500 errors out of 1,000,000 requests and `/api/checkout` has 50 out of 100, the count points the wrong way and the rate points the right way. Print both.

The diagram shows each line's path through the script: parsed lines feed the counters, unparsed lines feed the skip count, and both reach the output on different streams.

```mermaid
flowchart LR
  F["access.log<br/>access.log.1.gz"] -->|"one line at a time"| M{"regex<br/>matches?"}
  M -->|"no"| S["skipped += 1"]
  M -->|"yes: strip ?query"| T["total[path] += 1"]
  T -->|"status 5xx"| E["errors[path] += 1"]
  E -->|"most_common(top)"| O["report on stdout<br/>count, total, rate"]
  S -->|"summary"| R["stderr"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef ok fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
  class F src
  class T,E,O ok
  class M,S,R warn
```

## Worked example

**The script** (Python 3.12, standard library only):

```python
#!/usr/bin/env python3
"""Count 5xx responses per path in nginx 'combined' access logs."""
import argparse
import gzip
import re
import sys
from collections import Counter

LINE = re.compile(
    r'(?P<addr>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<target>\S+) [^"]*" '
    r'(?P<status>\d{3}) (?P<bytes>\d+|-)'
)

def open_log(path):
    if path == "-":
        return sys.stdin
    if path.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, encoding="utf-8", errors="replace")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+", help="log files, .gz allowed, - for stdin")
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args()

    errors, total, skipped = Counter(), Counter(), 0
    for path in args.files:
        with open_log(path) as fh:
            for line in fh:                      # one line at a time: constant memory
                m = LINE.match(line)
                if not m:
                    skipped += 1
                    continue
                path_only = m["target"].split("?", 1)[0]   # drop the query string
                total[path_only] += 1
                if m["status"].startswith("5"):
                    errors[path_only] += 1

    print(f"{'5xx':>5} {'total':>6} {'rate':>6}  path")
    for p, n in errors.most_common(args.top):
        print(f"{n:>5} {total[p]:>6} {n / total[p]:>6.0%}  {p}")
    print(f"skipped {skipped} unparsed line(s)", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
```

**A real run** on a nine-line sample log. The sample includes a TLS handshake line (`"\x16\x03\x01"`), a line of garbage and a user agent with escaped quotes. The second file is the same log gzipped:

```text
$ python3 errors_by_path.py access.log access.log.1.gz
skipped 4 unparsed line(s)
  5xx  total   rate  path
    4      6    67%  /api/orders
    4      6    67%  /api/checkout
```

Each file has two lines that don't parse, so 4 are skipped in total. `/api/orders?id=1`, `/api/orders?id=2` and `/api/orders` are counted as one path. The skip summary goes to stderr, so `> report.txt` captures only the table.

**Memory on a large file** (real measurement, a generated 1,000,000-line, 99.6 MB log, using `/usr/bin/time`):

| Approach | Peak memory (max RSS) |
| --- | --- |
| The script above, iterating line by line | 12.7 MB, 0.68 s in total |
| `open(...).readlines()` alone, before any parsing | 160 MB |

The streaming version's memory doesn't grow with the file; `readlines()` grows with it.

## What changes if…

**Follow-up:** “The logs are 40 GB a day across ten servers, and people want this every five minutes. Do you keep the script?”

<details>
<summary>Answer</summary>

No. Keep the script for one-off investigations, but don't make it the monitoring system. At that volume and frequency, you'd be re-reading huge files on every server every five minutes.

Instead:
- **Ship the logs to a central store** (CloudWatch Logs, Elasticsearch, Loki or a similar tool) and query them there.
- **Better still, emit metrics at the source.** Count requests by route and status in the application or the proxy, and alert on the 5xx rate. A metric costs the same whatever the traffic.

For the script itself, the next steps are a `--since` time filter, and grouping by a route template (`/api/orders/{id}`) rather than the raw path, so IDs in the path don't create millions of keys.

**Common mistake:** treating unique paths with embedded IDs, like `/users/8812/orders`, as separate keys. The counter grows without limit, memory climbs, and the top-10 list fills with single hits. Normalise the IDs, or group by the route the application defines.

</details>

## Practice and references

**Exercise:** Extend the script with a `--status` option that takes a prefix such as `4` or `50`. The default stays `5`. Then report the top paths for 404s on the sample log. What does it print, and why does one path appear even though it never returns 5xx?

<details>
<summary>Answer key</summary>

Replace `m["status"].startswith("5")` with `m["status"].startswith(args.status)`, and add `parser.add_argument("--status", default="5")`. Rename the `5xx` column header to `match` too; otherwise the real output still says `5xx` above a 404 count.

On the sample log, `--status 404` prints one row: `/api/checkout` with 1 match out of 3 requests (33%). That path had two 5xx errors and one 404, and the 404 is a separate request that the new filter now counts. The total column still counts every parsed request to that path, so the rate stays meaningful.

It runs locally with no cost.

</details>

**References**

- Official: [nginx ngx_http_log_module](https://nginx.org/en/docs/http/ngx_http_log_module.html) — Reading goal: read the predefined `combined` format and how default escaping writes `\xXX`.
- Official: [Python re module](https://docs.python.org/3/library/re.html) — Reading goal: use named groups and compiled patterns.
- Official: [Python collections.Counter](https://docs.python.org/3/library/collections.html) — Reading goal: see how `most_common()` orders results.
- Official: [Python gzip module](https://docs.python.org/3/library/gzip.html) — Reading goal: open compressed files in text mode with `'rt'`.
- Study: [Python regular expression guide](https://docs.python.org/3/howto/regex.html) — Reading goal: practise building and testing a pattern step by step.

**Related:** [F-020 disk full but du disagrees](F-020-disk-full-but-du-disagrees.md)
