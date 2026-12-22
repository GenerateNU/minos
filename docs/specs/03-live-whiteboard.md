# Spec 03: candidate links and live work

## Share an interview

The session's interviewer can create a link in the console while the session is
in progress. Show it once for private copying. Creating another replaces it.
The interviewer or any Chief can revoke it. Replacement and revocation immediately
close every candidate socket for that link, including idle tabs. Staff stay connected.

Use a random secret with at least 256 bits of entropy, bound to one session.
Store only its digest. Put the secret in the URL fragment. An inline script
removes the fragment before the app loads. Exchange it in a same-origin POST body for a
session-scoped HttpOnly candidate cookie. Apply spec 07 cookie protections and
Origin checks. Refresh works without the fragment. Every grant depends on the
original link remaining valid. Never put secrets in paths, queries, logs or
events. Use no-store and no-referrer. Give the same request-a-new-link message
for missing, invalid, replaced, revoked and expired access.

The server expires the link 24 hours after creation and each cookie 12 hours
after redemption. Redeeming a valid link again never extends an earlier
cookie or the link itself. Check credentials before locking the session row
and recheck under the lock before making changes.

Submission ends the interview. Freeze all work immediately. For up to five
minutes after submission the link can still show the final current part read
only. The earliest applicable deadline wins. Reject a late edit and restore
the saved state without disconnecting a viewer who still has access.
Wrap up has no current part and shows a waiting or finished message only.
At the deadline close candidate sockets and clear the view. Unlock invalidates
the old link permanently. A new interview link requires an explicit action.

## What each person sees

- Use the restricted current-part response in [spec 06](06-sessions-api.md)
  plus that part's shared work. Candidate routes always use candidate permissions,
  even in a browser signed in as a Chief. A link grants no staff access.
- Follow part changes automatically. Clear the previous view, stop its updates
  and reject late edits. Never let the browser choose a different part.
- Staff sockets require a valid sign-in cookie. Require the exact configured
  APP_ORIGIN on every socket before sending data. Apply the API policy in
  [spec 07](07-accounts-and-auth.md) at join and throughout the connection.
  Stop access on logout, expiry or loss of permission. Only the owner edits
  as staff. The debrief fetches saved work once per page load for authorized
  staff. It is read only and opens no live sockets.
- Serve all candidate page resources, including Excalidraw fonts, from the
  web origin. Loading and using the page makes no third-party requests.

## Boards and code

Each whiteboard part has its own board per session. Both participants draw.
Initialize once from the session snapshot's starting scene or an empty board.
Returning to a cleared board must leave it empty. Send changed elements only.
While drawing, combine changes and send at most 20 updates a second, each with
the latest version of every element changed since the last send. Always send
the final state when a stroke, drag or text edit ends.
For each id the higher version wins, then the lower versionNonce. Keep the
stored element on an exact tie. Keep deleted elements for conflict checks so
stale edits cannot restore them. Send the winning state back to losing clients.

Each editable code material marked candidate or both has a separate room keyed
by session, part and original material position. Start with the snapshot text.
The candidate types and the interviewer follows. Either can reset to the
snapshot original. Last accepted text wins, including empty text. Never run
code. Read-only and interviewer-only materials have no shared room.

## Live rooms and saving

Exactly one API process owns every live room, see
[decision 0006](../decisions/0006-in-memory-live-rooms.md). Load a room from
Postgres when its first socket joins and keep it in memory while anyone is
connected. Apply each update in order per room: validate it, check the
socket's access and the session state held in memory, merge it, acknowledge
it as applied and relay the changes to the room's other sockets at once. No
database round trip per update and no polling for peer changes.

Save changed rooms to Postgres in the background, at most about one second
after the first unsaved change, even while edits keep arriving. Also save
before a part change, submit, unlock or session deletion takes effect, when
the last socket leaves a room, and on shutdown before the process exits.
After each commit tell every socket which of its updates are saved. If a save
fails, keep the room marked unsaved, retry with backoff and log the failure
without content. Never report an update as saved before its commit. If a
save required by a part change, submit or unlock fails, the action fails
with a clear message and changes nothing.

Never blindly overwrite the database. During a deploy two processes can
briefly hold the same room. Each save reads the stored room under a row
lock, merges boards by the version rules and writes the result. For code,
a save only replaces the text it last loaded or saved. Otherwise the
process drops its copy, reloads and closes the room's sockets so they
resync.

Bound each socket's queue of outgoing messages. A socket that falls behind
is closed so it reconnects and resyncs, without delaying anyone else.

Delete all associated work and grants with the session, including the room
in memory. Keep content out of logs, errors and events. Hide SQL parameter
values in database errors and logs.

## Recovery

Show peer edits within 150 ms under normal conditions. On a dropped
connection show reconnecting, pause editing and retry automatically with
backoff. On every join send the full saved state before live changes. Then
the client resends every update the server had not confirmed as saved. The
merge rules make a resent board element harmless when newer work exists.
Resend code text only if the server's text equals text this client had
confirmed as applied or saved, so a brief disconnect keeps its typing but a
reset or someone else's newer text is never overwritten. Flag
anything that could not be resent. Stop retrying on loss of access. If sync
stays down, the candidate can share their screen.

## Ending access

Revoking or replacing a link, submit, unlock, logout, disabling and demotion
end live access within one second. The API pushes each change to the open
sockets it affects as soon as the change commits: close sockets that lost
access, make sockets read only when editing ends, and move candidates off
a part that is no longer current. Enforce link, cookie and login expiry and
the five minute read window with timers on each socket. As a backup every
socket rechecks its access in Postgres at least every 10 seconds, which
catches changes made outside the API process, such as operator commands.
Register a joining socket before its final access check, so a change that
commits during the join still reaches it.

## Limits

Reject binary input, malformed messages and updates over 1 MiB of UTF-8 JSON.
Limit code to 100,000 characters. Limit each saved scene to 4 MiB of UTF-8
JSON and 5,000 elements including deletions. Check the resulting scene as
well as the incoming batch.

Validate every element before use, including starting scenes after filling
in defaults. Require unique nonblank ids per batch, supported drawing types,
bounded integer versions, nonces, seeds, update times, font families,
roundness types and segment indices, boolean deletion flags, finite geometry
and well-formed nested points, text and bindings where applicable. Reject
embedded content, external resources and unsupported fields. Reject the
whole invalid update without saving or relaying any part. Show a clear error
and keep the last saved state.

## Acceptance

Under the $7 plan limits in [capacity](../ops/capacity.md), 10 interviews
keep p95 peer delay under 150 ms with no lost edits or dropped connections.
Run two browsers through a real interview. Open the link without signing in,
edit and reset code, draw from both browsers, switch parts and return. Check
refresh, network loss and API restart against saved work. Revoke with multiple
tabs open and verify a replacement link restores the work. Submit, check the
read-only debrief and confirm candidate access ends on time.
