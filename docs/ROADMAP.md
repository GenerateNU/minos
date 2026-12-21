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
- Google sign-in with a staff allowlist and Chief and Interviewer roles
- Deploy

Deferred until after testing:

- Candidate list
- CSV export and score distribution

Order: finish template validation, then a throwaway spike of the whiteboard relay (kept off main, with a short report on what we learned), then continue with the rest.

## Now

- Deploy for Chief testing ([spec 08](specs/08-deployment.md)). Google sign-in and live candidate work have shipped.

## PR 5 plan: account and deployment checks

Carry forward the independent review of [PR 12](https://github.com/GenerateNU/minos/pull/12). Keep the checks already covered in PR 12 when extending these flows.

### Live work follow-up

- Check references between board elements, including missing targets.
- Revisit the 400 ms polling design. Measure database load and sync delay with multiple rooms before choosing a replacement.

### Chief recovery

- Exercise `accounts.issue` for an Interviewer (refused), a disabled Chief and an unknown email (both 404). Check that the web fallback refuses another Chief as well as the caller.
- Issue a CLI link, then revoke it through `/auth/revoke-link`, demote the Chief or disable the Chief before redemption. All three should invalidate it. Keep the demotion case already tested.
- Run the CLI itself. Check argument parsing, the single private link on success and the exit code and output from `parser.error`.

### Allowlist enrollment

- Keep cancellation without a code and failed exchange retry coverage. Check that neither the redirect nor the response reveals a pending address on any failure.
- Race two first sign-ins for one pending email. Only one account can be created and the losing subject cannot claim it.
- Race removal against enrollment using separate database connections. Verify the outcome matches one of the two sequential orders covered in PR 12.
- Race bootstrap against the first Chief's Google sign-in. Only one first Chief may enroll and no stale bootstrap entry may survive.

### Logout and expiry

- Retain the missing-Origin logout check and the 12-hour Max-Age and root Path assertions. After concurrent demotions, check that the losing Chief's old cookie gets 401 or has lost Chief privileges.
- In Playwright, expire a login and check that a 401 clears private UI. Sign out, go back and check the pageshow reload. Check other open tabs too.

### Same-origin proxy

- Add a repeatable Playwright run with `next build` and `next start` alongside dev. Check that Cache-Control: no-store survives the /api proxy and that opening a recovery link removes the secret from the address bar.
- Test HideCallback with access logs containing a callback query. Confirm the query stays out of logs.
- Cookies ignore ports. On localhost the minos cookie can also reach the API on port 8000. Keep direct API Origin checks and test writes from the wrong port.

### Migration and test cleanup

- Test the migration against existing interviews. It must stop without deleting data or assigning an owner.

## Later

- Admin page for uploading templates
- Candidate list, CSV export and score distribution
- Project skills for writing specs and templates
- Bands (labels for score totals), once we have real totals from interviews

## Open questions

- Reassess free hosting before interview weeks. See [decision 0005](decisions/0005-hosting.md).
- The "what this candidate does well" line: proposed, confirm before building.
