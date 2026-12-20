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

## Later

- Admin page for uploading templates
- Live shared whiteboard
- Candidate list, CSV export and score distribution
- Project skills for writing specs and templates
- Bands (labels for score totals), once we have real totals from interviews

## Open questions

- Where to host, decided in the deploy PR. There is no custom domain yet. Either a Generate subdomain (for example `minos.<domain>` and `api.minos.<domain>`), or one Render service serving the web app and the API from one origin. Render's free tier while testing, paid only during interview weeks if needed. It must support WebSockets and not sleep during an interview. Until then, sign-in assumes the web app and API share one origin (same-site cookies), and nothing is designed around a cross-site setup.
- The "what this candidate does well" line: proposed, confirm before building.
