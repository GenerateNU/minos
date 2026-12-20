# Roadmap

Already done: repo setup, specs, the Socratic tutor skill, the API and web app skeletons, CI, local Postgres (Docker) and migrations with Neon for the deployed database, template validation and import, scoring, the sessions API, the interviewer console and debrief scorecard.

## Milestone: MVP for Chief testing

In:

- Template validation and a synthetic template for Chief demos
- Scoring
- Sessions API
- Interviewer console
- Debrief scorecard
- Live shared whiteboard, with candidate session links
- Google sign-in with invite binding and Chief and Interviewer roles
- Deploy

Deferred until after testing:

- Candidate list
- CSV export and score distribution

Order: finish template validation, then a throwaway spike of the whiteboard relay (kept off main, with a short report on what we learned), then continue with the rest.

## Now

- Staff accounts, Google sign-in and access rules in [spec 07](specs/07-accounts-and-auth.md)

## Next

- A throwaway spike of the live whiteboard relay, kept out of main

## PR 5 plan: account and deployment checks

Carry forward the independent review of [PR 12](https://github.com/GenerateNU/minos/pull/12). Keep the checks already covered in PR 12 when extending these flows.

### Chief recovery

- Exercise `accounts.issue` for an Interviewer (refused), a disabled Chief and an unknown email (both 404). Check that the web fallback refuses another Chief as well as the caller.
- Issue a CLI link, then revoke it through `/auth/revoke`, demote the Chief or disable the Chief before redemption. All three should invalidate it. Keep the demotion case already tested.
- Run the CLI itself. Check argument parsing, the single private link on success and the exit code and output from `parser.error`.

### Invite binding

- Keep cancellation without a code and failed exchange retry coverage. Check that neither the redirect nor the response reveals the invited address on any failure.
- Test mixed case on the Google side too. Check non-ASCII addresses against the rule to ignore case only.
- Race first-Chief bootstrap requests through redemption. Exactly one first Chief can enroll.

### Logout and expiry

- Retain the missing-Origin logout check and the 12-hour Max-Age and root Path assertions. After concurrent demotions, check that the losing Chief's old cookie gets 401 or has lost Chief privileges.
- In Playwright, expire a login and check that a 401 clears private UI. Sign out, go back and check the pageshow reload. Check other open tabs too.

### Same-origin proxy

- Add a repeatable Playwright run with `next build` and `next start` alongside dev. Check that Cache-Control: no-store survives the /api proxy and that opening an invite or recovery link removes the secret from the address bar.
- Test HideCallback with access logs containing a callback query. Confirm the query stays out of logs.
- Cookies ignore ports. On localhost the minos cookie can also reach the API on port 8000. Keep direct API Origin checks and test writes from the wrong port.

### Migration and test cleanup

- Test the migration against existing interviews. It must stop without deleting data or assigning an owner.
- Remove the misleading comment and unused Chief cookie from `test_revoke_pending_and_login`.

## Later

- Admin page for uploading templates
- Live shared whiteboard
- Candidate list, CSV export and score distribution
- Project skills for writing specs and templates
- Bands (labels for score totals), once we have real totals from interviews

## Open questions

- Where to host, decided in the deploy PR. There is no custom domain yet. Either a Generate subdomain (for example `minos.<domain>` and `api.minos.<domain>`), or one Render service serving the web app and the API from one origin. Render's free tier while testing, paid only during interview weeks if needed. It must support WebSockets and not sleep during an interview. Until then, sign-in assumes the web app and API share one origin (same-site cookies), and nothing is designed around a cross-site setup.
- The "what this candidate does well" line: proposed, confirm before building.
