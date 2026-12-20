# 0004: Google sign-in with a staff allowlist

Status: Accepted for PR 3. Replaces the sign-in line in [0001](0001-stack.md) and the "no outside sign-in" rule in [spec 00](../specs/00-scope.md).

## Context

Chiefs control who joins. Distributing enrollment links caused people to sign in from the home page without the link and fail even when their email was approved. Returning staff also need a way to prove who they are. Maintaining passwords and account recovery would fall to a new group of students each semester. Relying on a Chief to send a fresh link for every interview would make routine sign-in depend on a second person.

## Decision

Use Google OpenID Connect for staff. FastAPI handles the authorization code exchange. A Chief lists an email and a role in Minos. On first sign-in, match the verified Google email ignoring case only, consume the entry and bind the new account to Google's stable subject identifier. For returning users look up that subject first. Never use an email match to rebind or change an existing account. Google domain membership alone grants nothing.

A Chief can issue a short-lived, single-use sign-in link for an existing Interviewer who cannot sign in with Google. Anyone holding it can act as that Interviewer, so the Chief verifies the recipient and sends it privately. First enrollment requires Google. Only a server operator can issue a one-time Chief link during an outage.

Use opaque server-side sessions with a host-only cookie. Serve web and API on one origin, including in development. Hosting and a custom domain can wait. Candidates keep a separate, board-only access path.

## Consequences

First enrollment relies on Google's verified email claim alone. This avoids a separate inbox challenge and supports Google accounts with non-Gmail addresses. For addresses outside Gmail and Google Workspace, Google may have verified the mailbox when the account was created even though ownership has since changed. [Google's verification guidance](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token) explains this limitation. Chiefs should confirm the address before adding a person, especially a Chief. Pending approvals expire after 14 days to limit stale access. Expiry does not prove current mailbox ownership. After enrollment only the bound Google subject identifies the account.

The allowlist removes the need to deliver an enrollment secret. A Chief should remove pending entries when access is no longer intended. Minos needs a Google OAuth client and a working Google connection for enrollment. It stores no Google access or refresh tokens. During a Google outage signed-out Chiefs need a server operator. Minos owns revocation, session ownership and all permission checks. See [spec 07](../specs/07-accounts-and-auth.md).
