# Deploy Minos for Chief testing

Use [decision 0005](../decisions/0005-hosting.md) and the
[release checks](../manual-test-plan.md#chief-testing-deployment).
Only an authorized operator changes Render or Neon. Never use the production
database for automated tests. Use fictional candidate identities for rehearsals.

## First deploy

The Render CLI created `generate-minos` directly because the Blueprint plan
added a suffix to the service name. Render assigned the exact requested
hostname. Use the existing service for future releases. [render.yaml](../../render.yaml)
records the settings. Editing it alone does not change this service. Leave
the pending Blueprint unapproved. Before linking any Blueprint, verify its
plan adopts this service and creates no additional service.

1. In the Minos Neon project create a new branch called `chief-testing`.
   Prefer schema-only branching to avoid copying rows. Leave `production` and
   `dev` alone. Create an empty database named `minos_chief` from template0
   on the new branch with its own owner. Do not point Minos at an inherited
   database. Verify the branch, owner, database and absence of application
   tables before the first upgrade.
2. In Neon Connect select that database and role. Disable connection pooling.
   Keep the direct URL private, change the scheme to `postgresql+psycopg://`
   and preserve TLS options. The host must not contain `-pooler`. The API and
   startup migrations share this direct connection setting.
3. In Render, check the existing free Docker web service in Ohio. It runs
   one instance from main using the root Dockerfile, health path
   `/api/health` and Auto-Deploy set to After CI Checks Pass. Never add a
   second instance. Live rooms live in the API's memory, so a second copy
   would split each room ([decision 0006](../decisions/0006-in-memory-live-rooms.md)).
4. Check the following settings under Environment. The initial deploy
   starts automatically and startup refuses to run migrations or serve
   traffic while either Google setting is missing. Never put credentials
   in the repo, build arguments, command lines or logs.

| Render variable | Source |
| --- | --- |
| DATABASE_URL | Direct URL above |
| GOOGLE_CLIENT_ID | Google web OAuth client |
| GOOGLE_CLIENT_SECRET | Secret for that client |
| MINOS_ENV | production |
| APP_ORIGIN | https://generate-minos.onrender.com |

5. In Google Cloud, add this exact authorized redirect URI to the web OAuth
   client before entering both Google settings in Render.

   `https://generate-minos.onrender.com/api/auth/google/callback`

6. After Google setup, deploy the latest passing commit. Check the assigned public
   URL matches APP_ORIGIN exactly, without a trailing slash. Wait for
   `/api/health` to return 200, then bootstrap and import below.
   Sign in with Google, create a cycle, and use Staff to approve testers.
   Allow about a minute for a cold start after 15 minutes without incoming
   requests or WebSocket messages. An open idle tab is no guarantee of uptime.

## First Chief and private template

Run locally from `apps/api` at the deployed revision after `uv sync --locked`.
Use a private interactive terminal with echo suppression. The following Bash
function prompts for the direct SQLAlchemy URL separately for each command.
Its subshell discards the URL on exit. Never use tracing, save the URL in
`apps/api/.env`, export it to the parent shell or pass it to tests.

```bash
minos_production() (
  set +x
  set -eu
  read -r -s -p 'Direct chief-testing database URL: ' DATABASE_URL </dev/tty
  printf '\n'
  export DATABASE_URL
  export APP_ORIGIN=https://generate-minos.onrender.com
  exec .venv/bin/python "$@"
)
minos_production -m app.accounts bootstrap 'first-chief@example.org'
```

Substitute the verified Chief email and confirmed origin. On Windows use
Git Bash and `.venv/Scripts/python.exe`. Bootstrap replaces the pending list
before enrollment and refuses after any account exists. The Chief must sign
in with that Google address within 14 days. Confirm the Chief sees Staff.

The importer reads every JSON file in its argument folder. From the worktree
holding the private file, stage only v5 inside the ignored private directory.
Never include real materials in the build context, screenshots or a PR.

```bash
(
  set -eu
  private=../../templates/private
  stage=$(mktemp -d "$private/import.XXXXXXXX")
  trap 'rm -f "$stage/member-interview-v5.json"; rmdir "$stage"' EXIT
  cp "$private/member-interview-v5.json" "$stage/"
  minos_production -m app.template_import "$stage"
)
```

Confirm one version 5 import and check the template selector. A duplicate
is flagged and never overwritten. Check the existing version before retrying.

## Release and migrate

Outside interview weeks, Render builds from main after CI passes. Before
interview weeks set Auto-Deploy to Off in service settings and verify it. Freeze
manual deploys, restarts and configuration changes while rooms are active.
Deploys and restarts disconnect clients. The app saves every room before it
exits and browsers resend unsaved edits on reconnect, so work is lost only if
a browser closes during the restart. If sync stalls, pause edits and use screen sharing.
After the last session review queued changes, restore After CI Checks Pass
and verify the deployed commit.

Review migrations before merge. Confirm a usable Neon restore point and
test against disposable Docker Postgres. Use additive changes compatible
with the previous release. Remove old columns only after the rollback
window. On every boot the image takes advisory lock 731010 in the direct
database session, runs `alembic upgrade head`, closes the session and then
starts the servers. Free Render has no pre-deploy hook. A failed upgrade
stops startup. Inspect the revision and error class, fix the cause and
redeploy. Never bypass the lock, stamp over a failure or clear interviews.
Check the health URL and the release checks after each rollout.

## Roll back

1. Pause interviews and turn off automatic deploys. Record the live commit,
   configuration without secrets and the database revision from
   `SELECT version_num FROM alembic_version;`. Confirm a usable restore point.
2. Choose a known good release. From the repo root, replace `v0.1.0` with its
   tag and run `git fetch origin --tags` then `git rev-parse "refs/tags/v0.1.0^{commit}"`.
   Match the full SHA to the successful Render deploy for that release.
3. Compare the installed revision with the tag's Alembic head. **If a newer
   migration ran, do not start the old image.** Its startup upgrade may fail
   on an unknown revision. Keep the migration history and current schema.
   Revert the application changes in a reviewed PR, adapting the old code
   to the new schema as needed. Test against that revision in Docker and
   deploy the passing fix. If the revision is unclear, investigate before deploying.
4. If revisions match and the old app supports the current data and settings,
   open `generate-minos` in Render. Under [Manual Deploy](https://render.com/docs/deploys#deploying-a-specific-commit)
   choose Deploy a specific commit and select the SHA from step 2.
5. Confirm the live SHA matches the chosen tag or reviewed fix. Check
   `/api/health`, Google sign-in, saved work and a new demo edit. Restore
   After CI Checks Pass only once main is fixed, then verify the live SHA again.

Rolling back code leaves the database in place. For data damage, stop writes,
restore to a separate Neon branch, compare recent changes and obtain approval
before switching. Never run a blind downgrade.

## Rotate secrets

Schedule a quiet window. For Google create a replacement client secret,
update GOOGLE_CLIENT_SECRET in Render Environment, redeploy and test a
fresh sign-in before disabling the old secret. If replacing the client,
register the callback and update GOOGLE_CLIENT_ID too. For Neon rotate the
dedicated role password, immediately replace DATABASE_URL with the new
direct URL in Render and redeploy. Expect a connection interruption.
Check health, a signed-in read and a saved edit. Revoke superseded access
and update the operator's secret store. If exposure is suspected revoke
compromised credentials immediately and review active sessions separately.
