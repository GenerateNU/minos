# Local Google sign-in for PR 3

Local settings for [spec 07](specs/07-accounts-and-auth.md).

1. Create or select a development project in [Google Cloud](https://console.cloud.google.com/). Open Google Auth Platform, Branding, Get started. Use Minos Local, your support email and your developer contact email. Choose External, accept the policy and create. Skip optional logo and domain fields.
2. Under Audience keep Testing and add the Chief and Interviewer Google addresses as test users. Both addresses also need approval in Minos.
3. Under Data Access select openid and https://www.googleapis.com/auth/userinfo.email only. The request uses openid email. No Drive, Gmail or profile access.
4. Under Clients choose Create client, Web application, Minos Local Web. Leave Authorized JavaScript origins blank. Add exactly one Authorized redirect URI with no trailing slash.

   `http://localhost:3000/api/auth/google/callback`

5. Create the client. Save its ID and secret privately when shown. Add these lines to the ignored apps/api/.env alongside the existing local database setting, replacing the placeholders.

   ```dotenv
   MINOS_ENV=local
   APP_ORIGIN=http://localhost:3000
   GOOGLE_CLIENT_ID=replace-with-client-id
   GOOGLE_CLIENT_SECRET=replace-with-client-secret
   ```

Open the app on localhost:3000. The web server forwards /api/auth/google/callback to FastAPI at http://127.0.0.1:8000/auth/google/callback. Only the browser-facing URL goes in Google Cloud. Do not register the API port, Playwright ports or a production URL. No web secrets or separate redirect variable. Restart the API after editing its environment.

Set `MINOS_ENV=local` only on your workstation. Restart the API to enable [Swagger](http://127.0.0.1:8000/docs), [ReDoc](http://127.0.0.1:8000/redoc) and [OpenAPI](http://127.0.0.1:8000/openapi.json). Use the web origin for sign-in and staff actions.

## Upgrade a local PR 2 database and enroll the first Chief

Stop any old API and web servers. Start PowerShell at the repo root. Use the same Compose project that owns port 5433. These commands use the project named minos.

```powershell
docker compose -p minos up -d --wait db
docker compose -p minos exec -T db psql -U minos -d minos -c "SELECT count(*) FROM interview_sessions;"
```

If the count is positive and the interviews are disposable, the following command permanently deletes all local interviews and their dependent data. It preserves cycles and templates. Skip it if the count is zero.

```powershell
docker compose -p minos exec -T db psql -U minos -d minos -v ON_ERROR_STOP=1 -c "DELETE FROM interview_sessions;"
```

In the same terminal, pin the API to Docker for this shell. Run each command only if the preceding one succeeded.

```powershell
Set-Location apps/api
$env:DATABASE_URL = "postgresql+psycopg://minos:minos@localhost:5433/minos"
uv sync --locked
uv run --env-file .env alembic upgrade head
$chief = Read-Host "First Chief Google email"
uv run --env-file .env python -m app.accounts bootstrap $chief
uv run --env-file .env uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Bootstrap lists the first Chief email. Repeating it before enrollment replaces that entry. Once an account exists, bootstrap refuses to run.

In a second PowerShell terminal at the repo root, start the web app with Node 24 and pnpm.

```powershell
Set-Location apps/web
pnpm install --frozen-lockfile
pnpm dev --port 3000
```

If dependencies are already installed and pnpm is unavailable, use `npx.cmd --yes node@24 ./node_modules/next/dist/bin/next dev --port 3000` from apps/web.

Open http://localhost:3000 and sign in with your Chief Google account. In **Staff**, enter the second Google email, choose **Interviewer** and click **Add to allowlist**. Open the same home page in a separate browser profile and sign in with the second account. There is no enrollment link.

First sign-in must happen within 14 days. If the first Chief approval expires, repeat bootstrap. For other staff, check the expiry in **Staff** and choose **Re-add** to renew the same role. After enrollment, use **Disable** to block access.

## Recovery

For a Google outage, a server operator can run `uv run --env-file .env python -m app.accounts recover chief@example.org` for an active Chief. Verify the recipient separately. Share the printed link privately. It expires after ten minutes or one use. Never paste links into issues, logs or screenshots. Configure any future proxy to omit callback queries from access logs.

Google references: [consent](https://developers.google.com/workspace/guides/configure-oauth-consent), [web server flow](https://developers.google.com/identity/protocols/oauth2/web-server), [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).
