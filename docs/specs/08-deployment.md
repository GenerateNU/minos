# Spec 08: Chief testing

Serve the web app, API and live sockets at one HTTPS origin on one free
Render instance. Run exactly one API process with one worker. Live rooms
live in its memory, see [decision 0006](../decisions/0006-in-memory-live-rooms.md). Only the web port is public. GET /api/health must reach the
API. Stop the container if either process exits. Refuse missing configuration,
non-HTTPS origins and non-production modes. Keep spec 07 protections through
the proxy, including secure cookies, exact origins, private responses and
callback query redaction. Exclude test sign-in, local environment files and
private templates from both Docker context and image. Disable API docs.

Before serving traffic, serialize Alembic upgrades with a session advisory
lock over a direct Postgres connection. Fail closed on migration errors.
Neon closes every connection when it suspends an idle database, so check a
pooled connection before reusing it and never fail the first request after a
quiet spell. Keep Chief testing separate from dev.

Back up the live database by hand at least daily during interview weeks and
before migrations. A backup counts only if the script read every table back
and matched the row counts. Keep backups outside the repo for 14 days and
restore only into a new, empty database. Operator commands receive the production
database URL only for their own lifetime.

CI builds and exercises the production image with disposable local Postgres.
Open two synthetic interviews with separate candidates under a 512 MiB limit.
Check isolation, live edits, saved work and automatic reconnect after a
container restart. Report idle, active and peak memory. Pause for review above
400 MiB. Disable auto-deploy during interview weeks to avoid dropping rooms.
