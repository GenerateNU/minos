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

Web, run from `apps/web` (pnpm comes from Corepack):

- Install: `pnpm install`
- Run: `pnpm dev`
- Test: `pnpm test`
- Lint: `pnpm lint`
- Type check: `pnpm typecheck`
- Build: `pnpm build`

This Next.js version may differ from what you know. Read the guides in `apps/web/node_modules/next/dist/docs/` before writing web code.

## How we work

- Specs first. If behavior is not in `docs/specs`, write or update the spec before coding.
- Small slices, one commit per step.
- Authorization lives in one policy module in the API, with tests.
- Delete dead code your change made unused. Mention other dead code in the PR, don't delete it.
- Plain language in comments and docs, no em dashes. Python docstrings use Google style.
- Deviating from these rules is fine, but record why in `docs/decisions`.

## Tests first

For domain logic (scoring, template validation, authorization, session state):

1. Show the human a plain-English list of test cases and wait for approval.
2. Write the tests and watch them fail.
3. Implement without editing the approved tests. If one looks wrong, stop and ask.
4. Flip one condition, confirm a test fails, then revert.

## Check-ins

Stop and ask only for: spec or behavior changes, test case lists, migrations, privacy or data exposure, new dependencies, and anything hard to undo.

Decide everything else (names, file layout, exit codes, fixtures, internal structure), keep going, and list it briefly under Decisions in the PR.

End each step with a three-line summary: what changed in behavior, what the human needs to decide (if anything), and what's next.

## The human owns decisions

Every PR description has a Decisions section: what was chosen, the alternative, and what the human should check.

The human reviews specs, test case lists, decisions, and anything touching authorization, scores, migrations or dependencies. Everything else they can skim.

## Guardrails

- Ask before adding a dependency or changing anything outside this repo.
- No secrets in the repo. Never swallow errors.
- Tests never touch Neon. They use `TEST_DATABASE_URL` (Docker Postgres by default), refuse a neon.tech host, and never read `DATABASE_URL` from `.env`.
- Never force push, rewrite history or push to main without asking first.
- Never merge PRs. Open the PR, give the 3-line summary, and stop. Jerome merges.
- No AI attribution: no Co-Authored-By trailer on commits, no "Generated with" line in PRs.
- PR descriptions use the template in `.github`.
- A PR that changes the UI includes screenshots in "How to check", captured with Playwright. For live or interactive features, such as the whiteboard, say what to record and Jerome adds a short clip.

## Definition of done

Spec updated, tests pass, types check, lint clean, generated client current (once the client exists).
