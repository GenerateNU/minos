# 0004: Google sign-in for invited staff

Status: Accepted for PR 3. Replaces the sign-in line in [0001](0001-stack.md) and the "no outside sign-in" rule in [spec 00](../specs/00-scope.md).

## Context

An invite controls who joins. Returning staff also need a way to prove who they are. Maintaining passwords and account recovery would fall to a new group of students each semester. Relying on a Chief to send a fresh link for every interview would make routine sign-in depend on a second person.

## Decision

Use Google OpenID Connect for staff. FastAPI handles the authorization code exchange. A Chief chooses the address and role in Minos. First sign-in requires both the invite and a matching verified Google email. Bind the account to Google's stable subject identifier. Google domain membership alone grants nothing.

A Chief can issue a short-lived, single-use sign-in link for an existing Interviewer who cannot sign in with Google. Anyone holding it can act as that Interviewer, so the Chief verifies the recipient and sends it privately. First enrollment requires Google. Only a server operator can issue a one-time Chief link during an outage.

Use opaque server-side sessions with a host-only cookie. Serve web and API on one origin, including in development. Hosting and a custom domain can wait. Candidates keep a separate, board-only access path.

## Consequences

Minos needs a Google OAuth client and a working Google connection for enrollment. It stores no Google access or refresh tokens. During a Google outage signed-out Chiefs need a server operator. Minos owns revocation, session ownership and all permission checks. See [spec 07](../specs/07-accounts-and-auth.md).
