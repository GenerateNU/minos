# AGENTS.md

Minos is an interview scoring platform for the Data branch at Generate Northeastern. Interviewers run a live interview from a template and score the candidate, and Chiefs compare candidates in a debrief. Leaders rotate every semester, so keep the code readable and lean.

## Repo layout

- `apps/web`: Next.js thin client. No server actions, no direct database access.
- `apps/api`: FastAPI, the only thing that touches the database.
- `docs/specs`: behavior specs. The source of truth for what the app does.
- `docs/decisions`: decision records, such as the stack choice.
- `docs/design`: link to the wireframes.
- `docs/ROADMAP.md`: what's now, next and later.
- `templates`: synthetic interview templates (JSON) for public tests and Chief demos.

## Commands

Database, run from the repo root: `docker compose up -d` starts local Postgres on port 5433.

API, run from `apps/api`:

- Install: `uv sync`
- Local config: `cp .env.example .env`
- Migrate: `uv run --env-file .env alembic upgrade head`
- New migration: `uv run --env-file .env alembic revision --autogenerate -m "short description"`
- Run: `uv run uvicorn app.main:app --reload`
- Test: `uv run pytest`
- Lint and format: `uv run ruff check .` and `uv run ruff format .`
- Type check: `uv run mypy app tests`
- After changing an endpoint: `uv run python -m app.export_openapi`, then `pnpm gen:api` in `apps/web`. CI fails if either file is stale.

Web, run from `apps/web` (pnpm comes from Corepack):

- Install: `pnpm install`
- Run: `pnpm dev`
- Test: `pnpm test`
- Lint: `pnpm lint`
- Unused code and dependencies: `pnpm knip`
- Type check: `pnpm typecheck`
- Build: `pnpm build`
- End-to-end: `pnpm e2e` (Playwright). Starts its own API and web app on ports 8100 and 3100 against a local `minos_e2e` database that it empties first. Screenshots land in `e2e/screenshots/`. First time: `pnpm exec playwright install chromium`.

This Next.js version may differ from what you know. Read the guides in `apps/web/node_modules/next/dist/docs/` before writing web code.

## How we work

- Specs first. If behavior is not in `docs/specs`, write or update the spec before coding.
- Small slices, one commit per step.
- Authorization lives in one policy module in the API, with tests.
- Delete dead code your change made unused. Mention other dead code in the PR, don't delete it.
- Plain language in comments and docs, no em dashes. Python docstrings use Google style.
- Deviating from these rules is fine, but record why in `docs/decisions`.

## Testing

Default to end-to-end tests: Playwright drives the real web app and API against Docker Postgres, through the flow a user takes. Each run saves screenshots the human can look at.

1. The human describes a flow in plain language. Turn it into an E2E test.
2. Watch it fail, then build until it passes.

Write isolated tests only where E2E can't reach: privacy boundaries (candidate link exposure, tokens), template parsing and import, whiteboard conflict rules, and score math. For those:

1. Before the code, write the list of ways it could fail. The human skims it.
2. Write the tests and watch them fail.
3. Implement without editing the tests. If one looks wrong, stop and ask.
4. Flip one condition, confirm a test fails, then revert.

Don't write unit tests after the code. Keep the existing tests.

## Check-ins

Stop and ask only for: spec or behavior changes, failure lists, migrations, privacy or data exposure, new dependencies, and anything hard to undo.

Decide everything else (names, file layout, exit codes, fixtures, internal structure), keep going, and list it briefly under Decisions in the PR.

End each step with a three-line summary: what changed in behavior, what the human needs to decide (if anything), and what's next.

## The human owns decisions

Every PR description has a Decisions section: what was chosen, the alternative, and what the human should check.

The human reviews specs, failure lists, decisions, and anything touching authorization, scores, migrations or dependencies. Everything else they can skim.

## Guardrails

- Ask before adding a dependency or changing anything outside this repo.
- No secrets in the repo. Never swallow errors.
- Tests never touch Neon. They use `TEST_DATABASE_URL` (Docker Postgres by default), refuse a neon.tech host, and never read `DATABASE_URL` from `.env`.
- Never force push, rewrite history or push to main without asking first.
- Never merge PRs. Open the PR, give the 3-line summary, and stop. Jerome merges.
- No AI attribution: no Co-Authored-By trailer on commits, no "Generated with" line in PRs.
- PR descriptions use the template in `.github`.
- Every PR adds its own click-through checks to `docs/manual-test-plan.md` and links the relevant sections in "How to check".
- A PR that changes the UI includes screenshots in "How to check", captured with Playwright. For live or interactive features, such as the whiteboard, say what to record and Jerome adds a short clip.
- Put 3 to 5 key screenshots inline in the PR description with `gh pr edit --attach 'PATH#ALT TEXT'` (or `gh pr create --attach`). Reference each one in the body as `![alt text](./PATH)` so gh swaps in the uploaded link. Every screenshot needs alt text.
- Never commit screenshots to the repo. Screenshots only ever show made-up candidate data.

## Definition of done

Spec updated, tests pass, types check, lint and knip clean, generated client current (once the client exists).
