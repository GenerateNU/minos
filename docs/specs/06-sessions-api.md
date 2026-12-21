# Spec 06: sessions API

How the console, scorecard and candidate view talk to the API. Scoring rules are in [spec 02](02-scoring-and-visibility.md). Staff access and ownership follow [spec 07](07-accounts-and-auth.md).

## Data

Postgres tables, one migration:

- `cycles`: id, name (unique), active, created_at. No candidate data.
- `interview_sessions`: id, cycle, template id and version, template snapshot, format, candidate name and optional email, recording link, current part, strengths, status (`in_progress` or `submitted`), submitted_at, decision and rationale, decided_at, created_at.
- `scores`: one row per session and criterion, with level (empty until picked) and evidence.
- `session_red_flags`: one row per raised flag, with an optional note. Lowering the flag deletes the row; the event log keeps the history.
- `section_notes`: one row per session and part.
- `hints_used`: one row per session, part and hint number.
- `session_events`: type, part, data (ids and numbers only), time.

Every table that holds candidate data is the session or points at it with `ON DELETE CASCADE`. Deleting a cycle's sessions deletes all of their candidate data, and a test checks every table. A session points at its cycle with `ON DELETE RESTRICT`, so a cycle can't be deleted by mistake while it has sessions.

## Endpoints

- `GET /cycles` includes the active flag. Only Chiefs can create a cycle with `POST /cycles` (name) or set the active cycle with `PUT /cycles/{cycle_id}/active`. There is at most one active cycle.
- `GET /sessions` returns visible session summaries, newest first. Each has id, cycle id, candidate name, interviewer email, status and whether a decision is needed. The API filters by role before returning data. A submitted session without a decision needs a decision. Exclude evidence, notes, scores and candidate email.
- `GET /templates`: id, version and name of each imported template.
- `POST /sessions`: cycle, template id and version, format, candidate name, optional email. Snapshots the template and starts the first part.
- `GET /sessions/{id}`: the interviewer view. The snapshot, every score, flag, note and hint used, strengths, recording link, status, decision, seconds per part, and the totals (total, maximum, number scored, needs discussion, what is missing by part).
- `PUT /sessions/{id}/current`: the part to move to, or none for wrap up.
- `PUT /sessions/{id}/scores/{criterion}`: level (or none) and evidence.
- `PUT /sessions/{id}/red-flags/{flag}`: raised or not, and a note.
- `PUT /sessions/{id}/notes/{section}`, `PUT /sessions/{id}/strengths`, `PUT /sessions/{id}/recording`.
- `PUT /sessions/{id}/hints/{section}/{number}`: used or not.
- `POST /sessions/{id}/submit`, `POST /sessions/{id}/unlock`, `PUT /sessions/{id}/decision`.
- `GET /sessions/{id}/candidate`: the candidate view (see below).

## Active cycle

The first cycle becomes active automatically. When upgrading, the newest existing cycle becomes active. Creating another cycle leaves the active cycle unchanged. Switching it never moves an interview. Chiefs see all interviews in the active cycle on home. Interviewers see their own across all cycles. A Chief can still open any interview by id.

## Errors

- 404 for an unknown session, template or version.
- 422 for bad input: an unknown cycle, format, part, criterion, red flag or hint number, a level not on the scale, a blank candidate name, an email without one `@` between two non-empty parts, a recording link that is not http or https, a blank decision rationale, or a submit with something missing.
- 409 for any change to a submitted session, a second submit, unlocking a session that is not submitted, or a decision on a session that is not submitted.
- Error messages name ids and fields only. They never repeat what was typed, so candidate text never comes back in an error or reaches a log.

## Candidate view

Only the current part's id, title, type and prompt, and its materials marked `candidate` or `both`, each with its position in the part. Never the interviewer note, hints, follow-ups, criteria, red flags, scores, notes, strengths, the candidate's name or email, or interviewer-only materials. Until candidate links exist only authorized staff may preview it.

## Client

FastAPI's OpenAPI schema is exported to `apps/api/openapi.json`, and the web app's types are generated from it with openapi-typescript into `apps/web/lib/api-types.ts`. Both files are committed, and CI fails if either is stale.
