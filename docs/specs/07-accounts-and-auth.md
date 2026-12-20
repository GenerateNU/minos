# Spec 07: Accounts and auth

PR 3. [Decision 0004](../decisions/0004-google-sign-in.md) updates spec 00. Chief means Admin and Interviewer means Lead. This replaces the temporary everyone-is-admin plan in the roadmap and the anonymous access in spec 06.

## Join and return

1. An operator runs an API command with the first Chief's email. It prints a Chief invite once and refuses if any account exists. Reissuing before enrollment invalidates the previous bootstrap invite. Only one first Chief can be created, even under concurrent requests.
2. A signed-in Chief can invite an Interviewer or another Chief by email, copy the link once and deliver it privately. Show the selected role before issuing. Invites expire after 48 hours. Reissuing for the same address replaces the old invite. A Chief can revoke a pending invite. Reject invites for existing accounts.
3. Opening a link shows Continue with Google. A preview or page load consumes nothing. Preserve the invitation server side through account selection. Require a verified email matching the invite ignoring case only, with no other normalization. Keep dots, aliases and plus tags distinct. A mismatch lets the person retry with another Google account without revealing the invited address.
4. On success, check validity again and consume the invite, create the account with the invited role and issue a fresh login in one transaction. Enforce unique normalized email and unique Google subject. Never merge, rebind or change a role through an invite.
5. Returning staff choose Sign in with Google without a link. Look up the verified Google subject. An unknown subject cannot claim an account by matching its email. A changed email on the same subject keeps the original account and role. Do not silently change the stored contact address. No open registration.
6. Show the signed-in identity, role and Sign out. A Chief can disable staff or demote another Chief to Interviewer. Serialize changes so the last active Chief can never be disabled or demoted, even by concurrent requests. End all their logins and invalidate outstanding links immediately. Keep interview attribution. Demotion takes effect immediately and revokes outstanding credentials.

## When Google sign-in fails

A signed-in Chief verifies the person separately, selects an active Interviewer and copies a one-time sign-in link to send privately. It expires in 10 minutes. Reissuing or revoking invalidates it. Opening the page requires a separate Continue action. A successful POST consumes the link atomically and starts a normal login for that account only. No Google binding changes. The web fallback cannot enroll someone or sign in a Chief. During Google outages a server operator can issue a link for an active Chief with `uv run --env-file .env python -m app.accounts recover EMAIL`. Apply the same expiry, single-use and revocation checks. Only the server CLI may issue Chief links. An invalid, expired, revoked or used link shows the same request-a-new-link message.

## Who may do what

One FastAPI policy module checks the active account and current role on every request. Hide unavailable controls in the web app. Apply these rules to direct API calls too.

| Action | Interviewer | Chief |
| --- | --- | --- |
| List cycles and template summaries, start an interview | Yes | Yes |
| Read a session, including its scorecard and candidate preview | Own only | All |
| Edit interview fields, change part, submit | Own only | Own only |
| Unlock or record a decision | No | Any session |
| Create a cycle, manage invites and fallback links, disable staff or demote Chiefs | No | Yes |

Spec 02 locks and spec 06 validation still apply. Filter any session list before counting or returning results. No login gives 401 for staff data. Another interviewer's session looks missing (404), including on writes. A prohibited action on visible data gives 403. Check access before returning session details or validation clues. Health and sign-in entry points stay public.

Until spec 03 links exist, GET /sessions/{id}/candidate is a staff preview under the same read rule. Keep the restricted spec 06 response even for Chiefs. A session id alone never grants access. Candidate links will never sign staff in, and staff links cannot serve as board tokens.

## Ownership and history

Set required interview_sessions.interviewer_id from the authenticated account on creation. Reject client-supplied ownership or role overrides. Record the acting account id on every session event, including Chief actions, separately from the owner. Keep names, emails and credentials out of events. Account references must preserve history and cycle deletion must still remove all session data.

Start the migration with empty local interview sessions as agreed. Keep cycles and templates. The migration must stop on existing sessions without assigning a guessed owner or deleting data. Review the migration separately before running it.

## Browser and API

- Default to hiding /docs, /redoc and /openapi.json. Only an explicit MINOS_ENV=local enables them. CI exports the schema directly from the app.
- Send Cache-Control: no-store on the home page, including the invite, recovery and sign-in failure views. Logout expires the login cookie with the same path, domain scope, Secure, HttpOnly and SameSite attributes used to issue it.
- Accept only RS256 ID tokens. Require a matching authorized party (azp) if present, a nonempty email and a boolean true for email_verified. Reject issued-at times more than 60 seconds ahead to allow for clock drift. Existing accounts, including disabled ones, cannot be invited again in any casing (409).
- The browser uses /api on the web origin. Forward /api/* to FastAPI /*, including redirects and cookies. Use the configured APP_ORIGIN for links and callback URLs. Never trust a forwarded host or arbitrary return URL. After sign-in return to the app home.
- Request only openid and email. Use authorization code flow with PKCE S256. Bind random state and nonce to the initiating browser and invite for 10 minutes. Reject missing, mismatched, expired or replayed attempts. Verify the Google signature, issuer, audience, expiry, nonce, subject and verified email before issuing a login. Cancellation or provider failure leaves the invite usable and offers retry.
- Use random opaque credentials with at least 256 bits of entropy. Store only digests of invite, fallback and login tokens. Put link secrets in URL fragments, remove them from the address bar and send them in POST bodies. Never log tokens, callback queries, cookies, email or candidate data, including in proxy logs. Use no-store and no-referrer on auth pages and private responses.
- Issue a fresh host-only HttpOnly cookie with Path=/ and SameSite=Lax. Require Secure except on local HTTP loopback. Expire after 12 hours server side and in the browser. POST sign-out invalidates the login and clears the cookie. Clear private UI state on sign-out or expiry.
- Require the exact configured Origin on browser writes, including link redemption and logout. Reject missing or foreign origins. The Google callback is a GET protected by state. No cross-origin credentialed access.
- Automated tests use a local Google substitute, synthetic accounts and Docker TEST_DATABASE_URL only. No live credentials, production bypass or Neon. See [local setup](../google-sign-in.md).
