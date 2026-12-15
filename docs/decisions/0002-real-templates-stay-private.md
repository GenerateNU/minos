# 0002: Real templates stay out of the repo

Status: Accepted

## Context

The repo is public. Real interview templates hold the questions, hints, rubric anchors and expected answers. Candidates could read them before their interview.

## Decision

- The repo keeps fictional example templates only, in `templates/`. CI validates them and tests run on them.
- Real templates live in a `templates` table in Postgres, one row per template id and version.
- An import command reads real template JSON from `templates/private/`, which is gitignored, and validates each file with the same `Template` model before saving it.
- An admin upload page comes later, after the MVP.
- We do not rewrite git history. The TL template committed in `fcc22d9` stays in history.

## Consequences

- Version 1 of the TL template is readable in the public history. Interview owners decide whether to change its content before using it.
- Local work and Chief demos need the import step before a real template shows up.
- Tests never depend on real template content, so swapping a challenge never breaks a test.
