# 0006: Live rooms in memory, saved in the background

Status: Proposed

## Context

The stress test in [capacity](../ops/capacity.md) showed live sync failing
its 500 ms target with only 2 interviews on the $7 plan, while CPU sat near
30%. Every drawing update took a database transaction of about seven round
trips before it was acknowledged, and peers only saw changes when their own
socket polled Postgres every 400 ms. A single stroke sends updates faster
than one socket can save them.

## Decision

Keep each live room in the memory of the one API process. Apply and relay
updates without touching the database, and save changed rooms in the
background at most about a second later. Push access changes to open sockets
from the API, with a slower database recheck as a backup. The browser
combines drawing updates to at most 20 a second. See
[spec 03](../specs/03-live-whiteboard.md).

## Consequences

- Minos must run exactly one API process with one Uvicorn worker. A second
  worker or instance would hold a separate copy of the same room, so edits
  would be split and overwritten. Scaling out needs a shared room first,
  such as Postgres LISTEN/NOTIFY or Redis.
- A crash can lose up to about a second of applied but unsaved edits on the
  server. Clients keep those edits until they are confirmed as saved and
  resend them after reconnecting, so the work is lost only if the browser
  is closed in the same second.
- Access changes made outside the API process, such as operator commands,
  take effect within the backup recheck interval rather than within a second.
