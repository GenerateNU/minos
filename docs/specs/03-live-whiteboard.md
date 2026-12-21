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
For each id the higher version wins, then the lower versionNonce. Keep the
stored element on an exact tie. Keep deleted elements for conflict checks so
stale edits cannot restore them. Send the winning state back to losing clients.

Each editable code material marked candidate or both has a separate room keyed
by session, part and original material position. Start with the snapshot text.
The candidate types and the interviewer follows. Either can reset to the
snapshot original. Last accepted text wins, including empty text. Never run
code. Read-only and interviewer-only materials have no shared room.

## Persistence and recovery

One FastAPI instance manages connections. Serialize changes per room and
check access and session state before committing. Save accepted changes in
Postgres before acknowledging or broadcasting. Delete all associated work
and grants with the session. Keep content out of logs, errors and events.
Hide SQL parameter values in database errors and logs.

Show edits within about a second under normal conditions. On a dropped
connection show reconnecting, pause editing and retry automatically with
backoff. On every join send the full current state before live changes.
Replace stale local state and flag unsaved edits if interrupted. Never replay
old edits over newer work. Stop retrying on loss of access. If sync stays
down, the candidate can share their screen.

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

Run two browsers through a real interview. Open the link without signing in,
edit and reset code, draw from both browsers, switch parts and return. Check
refresh, network loss and API restart against saved work. Revoke with multiple
tabs open and verify a replacement link restores the work. Submit, check the
read-only debrief and confirm candidate access ends on time.
