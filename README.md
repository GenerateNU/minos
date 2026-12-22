# Minos

Generate Northeastern's Data branch uses Minos to run timed interviews from
templates. Candidates share code and a whiteboard through a session link.
Interviewers score independently, and Chiefs review the saved work and scores
during debrief.

**Chief testing only. Use made-up candidate data.**

## Seed library demo

The candidate edits packet labels and sketches a shelf.

![Candidate view with fictional seed packets and a shared sketch](https://github.com/user-attachments/assets/59954156-d911-427b-be84-c5bec707427a)

The interviewer sees the same sketch alongside private notes and scoring controls.

![Interviewer console with the seed shelf sketch and rubric](https://github.com/user-attachments/assets/77b663b9-e32d-45c9-9afb-3ac8210ce47b)

## Run locally

Use Docker Compose, Python 3.12 or newer, uv, Node 24 and pnpm via Corepack.
For a fresh setup, start in the repo root.

```sh
docker compose up -d --wait
cd apps/api
uv sync --locked
cp .env.example .env
```

Keep the local Postgres URL on port 5433. Follow the [Google sign-in setup](docs/google-sign-in.md)
to fill in `.env`. In the same terminal, replace the example email with your
Google test account. Run the migration, bootstrap and demo import once.

```sh
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m app.accounts bootstrap chief@example.org
uv run --env-file .env python -m app.template_import ../../templates
uv run --env-file .env uvicorn app.main:app --reload
```

In a second terminal from the repo root, start the web app.

```sh
cd apps/web
pnpm install --frozen-lockfile
pnpm dev
```

Sign in at [localhost:3000](http://localhost:3000) and create a cycle to try the demo.

See the [specs](docs/specs/), [deploy guide](docs/ops/deploy.md),
[changelog](CHANGELOG.md) and [roadmap](docs/ROADMAP.md).

## Contributing

Read [AGENTS.md](AGENTS.md) first. It has the working rules for people and coding agents.
