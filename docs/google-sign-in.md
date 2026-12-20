# Local Google sign-in for PR 3

Local settings for [spec 07](specs/07-accounts-and-auth.md).

1. Create or select a development project in [Google Cloud](https://console.cloud.google.com/). Open Google Auth Platform, Branding, Get started. Use Minos Local, your support email and your developer contact email. Choose External, accept the policy and create. Skip optional logo and domain fields.
2. Under Audience keep Testing and add the Chief and Interviewer Google addresses as test users. Minos still requires invitations.
3. Under Data Access select openid and https://www.googleapis.com/auth/userinfo.email only. The request uses openid email. No Drive, Gmail or profile access.
4. Under Clients choose Create client, Web application, Minos Local Web. Leave Authorized JavaScript origins blank. Add exactly one Authorized redirect URI with no trailing slash.

   `http://localhost:3000/api/auth/google/callback`

5. Create the client. Save its ID and secret privately when shown. Add these lines to the ignored apps/api/.env alongside the existing local database setting, replacing the placeholders.

   ```dotenv
   APP_ORIGIN=http://localhost:3000
   GOOGLE_CLIENT_ID=replace-with-client-id
   GOOGLE_CLIENT_SECRET=replace-with-client-secret
   ```

Open the app on localhost:3000. The web server forwards /api/auth/google/callback to FastAPI at http://127.0.0.1:8000/auth/google/callback. Only the browser-facing URL goes in Google Cloud. Do not register the API port, Playwright ports or a production URL. No web secrets or separate redirect variable. Restart the API after editing its environment.

## Start and recover

From apps/api with a local Docker database and no existing interviews, run:

```sh
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m app.accounts bootstrap chief@example.org
uv run --env-file .env uvicorn app.main:app --reload
```

Replace the example address with your Google address. Start the web app with pnpm dev in apps/web. Open the printed invite privately. Repeating bootstrap before enrollment replaces the first invite. After enrollment use Manage staff to invite others.

For a Google outage, a server operator can run `uv run --env-file .env python -m app.accounts recover chief@example.org` for an active Chief. Verify the recipient separately. Share the printed link privately. It expires after ten minutes or one use. Never paste links into issues, logs or screenshots. Configure any future proxy to omit callback queries from access logs.

Google references: [consent](https://developers.google.com/workspace/guides/configure-oauth-consent), [web server flow](https://developers.google.com/identity/protocols/oauth2/web-server), [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).
