# S-021 · Why clock skew breaks systems, and how Linux keeps time

> “Explain why a few minutes of clock skew on one server can break authentication, TLS and distributed systems. How does Linux keep time in sync, and what's the difference between stepping and slewing the clock? How would you design time sync for a fleet on AWS?”

**ID:** S-021 · **Band:** Senior · **Technology:** Linux · **Style:** Concept · **Roles:** SRE, DevOps, Cloud Platform · **Domains:** Reliability, Security · **Also:** AWS · **Verified:** 2026-12-22

[← Senior index](README.md)

## What I’m listening for

- You can name what depends on agreed time:
  - certificate validity windows;
  - token expiry (`exp`, `nbf`);
  - Kerberos' skew limit;
  - request signing;
  - log correlation;
  - leases and ordering in distributed systems.
- You know **wall-clock** time (`CLOCK_REALTIME`, can jump) from **monotonic** time (`CLOCK_MONOTONIC`, never jumps). Measure durations and timeouts with the monotonic one.
- You can explain **slewing**: adjusting the clock rate gradually. **Stepping** sets it at once and can make time go backwards. You know why chrony steps only at boot (`makestep`).
- You know the AWS specifics:
  - the local Amazon Time Sync Service at `169.254.169.123`;
  - leap-second **smearing**;
  - not mixing smeared and unsmeared sources.
- You monitor offset, and treat a bad clock as an incident, not as noise.

## How I’d answer in the interview

<details>
<summary>Try answering aloud first, then reveal a model answer</summary>

“Lots of security and coordination relies on clocks agreeing.
- Certificates and tokens have validity windows. A client ten minutes behind sees a new certificate as ‘not yet valid’, and a server ahead rejects fresh tokens as expired.
- Kerberos rejects messages outside its skew limit, five minutes by default in MIT Kerberos.
- AWS rejects signed API requests when the instance's time is too far off.
- Logs from different hosts can't be put in order.
- Distributed systems that use leases or timestamps can make wrong decisions.

Linux has two kinds of clock. `CLOCK_REALTIME` is wall-clock time; it can jump if someone or something sets it. `CLOCK_MONOTONIC` only moves forward and isn't affected by those jumps. Timeouts and durations should use monotonic time, so a clock correction doesn't fire every timer at once.

A sync daemon like chrony corrects the clock in two ways. Slewing runs the clock slightly fast or slow until the offset is gone, so time never jumps. Stepping sets it at once, which is fast but can move time backwards. The usual setting, `makestep 1 3`, allows steps only in the first few updates after start, before applications rely on time, and slews after that.

On AWS, I'd point chrony at the local Amazon Time Sync Service, `169.254.169.123`, reached over the link-local network with no internet needed, and keep `time.aws.com` as a backup. Both smear leap seconds. So I'd never mix them with sources that don't smear. Then I'd export chrony's offset as a metric and alert above, say, 100 milliseconds, well before anything breaks.”

</details>

## How it works and why

**What breaks.**

| System | Rule | Skew symptom |
| --- | --- | --- |
| TLS | Certificate valid between `notBefore` and `notAfter` | Client behind: new certificate “not yet valid”; client ahead: old one “expired” early |
| Tokens (JWT, OIDC) | `iat`, `nbf`, `exp` checked against local time | Fresh tokens rejected; libraries often allow a small leeway |
| Kerberos | Messages outside the allowed skew are invalid | MIT Kerberos `clockskew` default is 300 seconds |
| AWS API | Requests are signed with a timestamp | AWS rejects requests whose signed time differs too much from the request time |
| Logs and traces | Ordered by timestamp | Effects appear before causes across hosts |
| Leases, caches, databases | Timeouts and ordering | Two holders of one lease, stale reads, wrong “last write wins” |

**Two clocks.** `clock_gettime(2)` documents `CLOCK_REALTIME`, the settable system-wide wall clock, and `CLOCK_MONOTONIC`, which is not settable. Monotonic time is not affected by discontinuous jumps in system time, but it is affected by gradual frequency adjustments. So durations, timeouts and rate limits should use monotonic time, and only timestamps meant for humans or other systems should use real time.

**Slew versus step.** chrony normally corrects an offset gradually, by speeding up or slowing down the clock. The default maximum slew rate is 83333.333 parts per million (one twelfth), and the tracking report shows the remaining correction. When the clock is far off, for example at first boot, slewing would take too long. `makestep threshold limit` lets chronyd step the clock if the offset exceeds the threshold, but only during the first *limit* updates. For example, `makestep 0.1 3` steps if the offset is above 0.1 seconds in the first three updates. The chrony docs say it's desirable on most systems to step only at boot, before programs that rely on time moving forwards are started.

**Leap seconds and smearing.** A leap second is a one-second adjustment to UTC. The Amazon Time Sync Service, local and public (`time.aws.com`), smears leap seconds: it spreads the extra second over many hours, so clients never see a 61-second minute. The EC2 PTP hardware clock does not smear. AWS recommends not using smeared and non-smeared sources together in one client, because they disagree during a leap second event.

**AWS time sources.** The local service is at `169.254.169.123` (IPv4) and `fd00:ec2::123` (IPv6, Nitro instances only), reachable from the instance without internet access. Amazon Linux configures chrony to use it by default. `time.aws.com` is the public endpoint, recommended only as a backup for instances.

The diagram shows a fleet design. Blue is the time source, green is chrony on each host, red is the monitoring path.

```mermaid
flowchart LR
  T["Amazon Time Sync Service<br/>169.254.169.123 (smeared)"] -->|"NTP, link-local"| C1["chrony on host A<br/>makestep 1 3"]
  T -->|"NTP, link-local"| C2["chrony on host B"]
  P["time.aws.com<br/>(smeared, backup)"] -.->|"NTP over internet"| C1
  C1 -->|"offset, stratum<br/>from chronyc tracking"| M["Metrics + alert<br/>offset over 100 ms"]
  C2 -->|"offset"| M
  classDef src fill:#dbeafe,stroke:#2563eb,color:#172554
  classDef host fill:#dcfce7,stroke:#15803d,color:#14532d
  classDef mon fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  class T,P src
  class C1,C2 host
  class M mon
```

## Worked example

Real output from two local tests.

**A certificate checked with a clock ten minutes behind.** A self-signed certificate created just now, verified at the current time and then with `-attime` set ten minutes earlier:

```text
$ openssl x509 -in c.pem -noout -startdate
notBefore=Dec 22 09:00:54 2026 GMT
$ openssl verify -CAfile c.pem c.pem
c.pem: OK
$ openssl verify -attime $(( $(date +%s) - 600 )) -CAfile c.pem c.pem
CN = api.example.test
error 9 at 0 depth lookup: certificate is not yet valid
error c.pem: verification failed
```

A client whose clock is ten minutes slow would reject a certificate issued in the last ten minutes, for example right after an automated renewal.

**Measuring offset without changing the clock.** chrony's `-Q` mode queries servers and prints the offset, but doesn't set the clock. Run in a container against the public Amazon Time Sync Service:

```text
$ chronyd -Q -t 25 'server time.aws.com iburst maxsamples 4'
chronyd version 4.5 starting (...)
Disabled control of system clock
System clock wrong by -1.021061 seconds (ignored)
```

The test laptop's virtual machine clock was about one second off, which is common in desktop virtual machines after sleep. On a server, the offset to watch comes from `chronyc tracking`, illustrative output:

```text
Reference ID    : A9FEA97B (169.254.169.123)
Stratum         : 4
System time     : 0.000012345 seconds fast of NTP time
Last offset     : -0.000004321 seconds
```

A chrony configuration for EC2, following AWS's example:

```text
server 169.254.169.123 prefer iburst minpoll 4 maxpoll 4
pool time.aws.com iburst
makestep 1 3
```

## What changes if…

**Follow-up:** “A host's clock was found 40 minutes fast in production. chrony is running. Do you let it slew back, or step it now?”

<details>
<summary>Answer</summary>

At chrony's default maximum slew rate of one twelfth, 40 minutes would take hours to correct, and the host would keep giving wrong times all that while. A one-off step is usually better, but it makes wall time jump backwards 40 minutes, so do it deliberately:

1. Take the host out of rotation.
2. Step the clock with `chronyc makestep`.
3. Restart services that keep time-based state, such as caches or lease holders.
4. Return it to service.

Then find out why: a disabled daemon, blocked UDP 123, a wrong source, or a virtual machine restored from a snapshot. Check what it signed, issued or logged while wrong: tokens with future `iat`, certificates, and database rows with future timestamps.

**Common mistake:** measuring timeouts or durations with wall-clock time in code. When the clock is stepped, every such timer fires early or late at once. That turns a time fix into an outage.

</details>

## Practice and references

**Exercise:** Create a short-lived self-signed certificate with OpenSSL. Verify it with `openssl verify -attime` at three times: now, 10 minutes ago and 31 days from now. Name the error for each failing case.

<details>
<summary>Answer key</summary>

Now: `OK`. Ten minutes ago: `error 9 ... certificate is not yet valid`, because the check time is before `notBefore`. Thirty-one days from now (for a 30-day certificate): `error 10 ... certificate has expired`, because it's after `notAfter`. These are exactly the errors a client with a slow or fast clock would see. The test is local and free; delete the key and certificate afterwards.

</details>

**References**

- Official: [clock_gettime(2)](https://man7.org/linux/man-pages/man2/clock_gettime.2.html) — Reading goal: compare `CLOCK_REALTIME` and `CLOCK_MONOTONIC`.
- Official: [chrony.conf(5)](https://chrony-project.org/doc/4.6/chrony.conf.html) — Reading goal: understand `makestep`, `maxslewrate` and leap-second handling.
- Official: [Precision clock and time synchronization on EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/set-time.html) — Reading goal: learn about the Amazon Time Sync Service, smearing and the PTP clock.
- Official: [Use the local Amazon Time Sync Service](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configure-ec2-ntp.html) — Reading goal: configure chrony for `169.254.169.123`.
- Official: [krb5.conf](https://web.mit.edu/kerberos/krb5-latest/doc/admin/conf_files/krb5_conf.html) — Reading goal: find Kerberos' `clockskew` setting.
- Study: [openssl-verify](https://docs.openssl.org/master/man1/openssl-verify/) — Reading goal: use `-attime` to test certificate validity at other times.

**Related:** [P-020 debug TLS with openssl s_client](../02-practitioner/P-020-debug-tls-with-openssl-s-client.md) · [S-011 signed commits and tags](S-011-signed-commits-and-tags.md)
