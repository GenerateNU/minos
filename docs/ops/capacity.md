# Capacity

The $7 plan fails the 500 ms target at 2 interviews and crashes at 6 when it runs out of memory, so there is no safe limit today.
Polling broke first: every drawing update waits for about seven database round trips and peers see changes only on a 400 ms poll, at 30% CPU.
The next PR keeps rooms in memory and saves them in the background, and adds the "after" numbers here.

## Before: $7 plan limits (0.5 CPU, 512 MiB)

| Interviews | CPU avg / p95 | Peak memory | Queries/s | DB connections | p95 / worst sync delay | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 31% / 72% | 147 MiB | 208 | 6 | 1,327 ms / 2,715 ms | Fail: latency |
| 6 | 81% / 101% | 511 MiB | 165 | 15 | 278 s / 303 s | Fail: out of memory, app exited |

At 6 interviews the API process was killed at the memory limit. Every socket
dropped and 7,406 unacknowledged edits were lost, but every acknowledged edit
was in Postgres. Two of the six interviews had large boards, which Postgres
returns in full on every 400 ms poll of every socket. The ramp stopped here.
The $25 ramp, soak and recovery runs were skipped and will run after the fix.

## Setup

- Production image from main (5431aba), run by [ops/stress.py](../../ops/stress.py)
  against Docker Postgres with synthetic data only.
- Render runs in Ohio and Neon in AWS us-east-2 (Ohio). A few read-only
  requests to production put one round trip at about 2.5 ms, so Postgres
  replies are delayed 2.5 ms with netem.
- Each interview has an interviewer and a candidate. Both draw, sending a
  stroke update every frame (60 a second) like the current client. The
  candidate types code and polls its part every second. The interviewer types
  notes and changes part every 3 to 6 minutes. Both refresh every 5 to 15
  minutes. Every third interview starts with two boards of 1,500 elements.
- Steps last 5 minutes. A step fails if p95 delay from one person's edit to
  the other person seeing it is over 500 ms, any edit is lost, any
  connection drops or the app restarts. Queries per second counts every
  statement, including BEGIN and COMMIT. Steps continue past latency-only
  failures to find what breaks first.
