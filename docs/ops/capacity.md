# Capacity

After the live sync fix, 10 interviews on the $7 plan sync with p95 3 ms (was 1,327 ms at 2), use 28% CPU and 229 MiB, and survive a restart with no lost edits.
With every board large for 20 minutes, p95 is 98 ms with no failed requests after raising Uvicorn's keep-alive, but memory reaches 462 MiB, above the 400 MiB review line.
Not yet measured: steps above 10 interviews and the 60 minute soak, so there is no breaking point or safe limit for the new design yet.

## After: $7 plan limits (0.5 CPU, 512 MiB)

Image from the live sync branch. Idle memory is about 123 MiB.

| Run | Interviews | CPU avg / p95 | Peak memory (per interview) | Queries/s | DB connections | p95 / worst sync delay | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A third large, first run | 10 | 27% / 41% | 230 MiB (10.5) | 111 | 7 | 3.0 ms / 282 ms | Fail: script counted 1 edit that raced a part change as lost |
| A third large, rerun | 10 | 28% / 43% | 229 MiB (10.6) | 111 | 8 | 3.0 ms / 206 ms | Pass |
| All large, first run | 10 | 47% / 80% | 360 MiB (23.7) | 109 | 8 | 38.7 ms / 566 ms | Fail: 1 HTTP 500 (app), 2 edits miscounted (script); another Docker build ran on the PC |
| All large, rerun | 10 | 38% / 58% | 332 MiB (20.8) | 109 | 7 | 22.2 ms / 404 ms | Fail: 1 HTTP 500 (app) |
| All large, 20 min, keep-alive 65 s | 10 | 52% / 97% | 462 MiB | 108 | 15 | 98 ms / 1,175 ms | Pass |
| Recovery: restart with 10 live | 10 | 34% / 98% | 231 MiB (10.8) | 102 | 17 | 3.2 ms / 328 ms | Pass |

- Recovery: the app was healthy 8.9 s after the restart and all 40 sockets had
  reconnected with full state by 17.4 s. Clients resent 33 unsaved edits and
  nothing was missing from Postgres. Drops and errors while the app was down
  are expected and not counted.
- The HTTP 500 was a candidate poll that Next could not proxy because Uvicorn
  reset the connection ("Failed to proxy ... ECONNRESET"). Likely cause, not
  reproduced on purpose in 460 idle tries: Next's proxy and Uvicorn both
  dropped idle connections after 5 s. Uvicorn now keeps them for 65 s. The
  20 minute run after that had no failed requests, where the earlier rate
  would predict about 4.
- In the 20 minute run boards keep growing as people draw, memory reached
  462 MiB and CPU p95 97%. One edit took over 3 seconds to be acknowledged,
  none were lost. My own E2E run overlapped its first minutes (client lag
  peaked at 76 ms). The soak will show whether memory levels off.
- Edits that reach the server during the save before a part change are
  rejected with "Read only. Last save restored.", as the spec requires for
  late edits. The script now counts them as rejected by design.
- In the first all-large run another agent built a Docker image on the same
  PC and the load client's event loop lagged 188 ms instead of the usual 28 ms.
- The rerun replaced only the first two rows' runs. Recovery ran once.

## Before: $7 plan limits (0.5 CPU, 512 MiB)

| Interviews | CPU avg / p95 | Peak memory | Queries/s | DB connections | p95 / worst sync delay | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 31% / 72% | 147 MiB | 208 | 6 | 1,327 ms / 2,715 ms | Fail: latency |
| 6 | 81% / 101% | 511 MiB | 165 | 15 | 278 s / 303 s | Fail: out of memory, app exited |

At 6 interviews the API process was killed at the memory limit. Every socket
dropped and 7,406 unacknowledged edits were lost, but every acknowledged edit
was in Postgres. Two of the six interviews had large boards, which Postgres
returns in full on every 400 ms poll of every socket. The ramp stopped here.
The $25 ramp was not needed after the fix. The soak follows in a separate PR.

## Setup

- Before: production image from main (5431aba). After: the live sync branch.
  Both run by [ops/stress.py](../../ops/stress.py) against Docker Postgres
  with synthetic data only.
- Render runs in Ohio and Neon in AWS us-east-2 (Ohio). A few read-only
  requests to production put one round trip at about 2.5 ms, so Postgres
  replies are delayed 2.5 ms with netem.
- Each interview has an interviewer and a candidate. Both draw like the web
  client of the time: every frame (60 a second) before, at most every 50 ms
  plus the final state after. The
  candidate types code and polls its part every second. The interviewer types
  notes and changes part every 3 to 6 minutes. Both refresh every 5 to 15
  minutes. Every third interview starts with two boards of 1,500 elements,
  or every interview in the all-large runs. After a reconnect, clients
  resend edits the server had not confirmed as saved.
- Steps last 5 minutes. A step fails if p95 delay from one person's edit to
  the other person seeing it is over 500 ms, any edit is lost, any
  connection drops or HTTP request fails, or the app restarts. The fix
  targets p95 under 150 ms at 10 interviews. Queries per second counts every
  statement, including BEGIN and COMMIT. Before, steps continued past
  latency-only failures to find what broke first. Edits only count as lost
  in Postgres if they were applied more than 3 seconds before the check.
