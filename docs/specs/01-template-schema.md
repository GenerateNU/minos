# Spec 01: template schema

Pydantic models are the source of truth. JSON Schema is exported from them.

## Models

- **Template**: id, name, version, scale (ordered levels with value and label, default 1 Not yet, 2 Meets, 3 Strong), formats (for example "75" and "90", each with total_minutes), sections, criteria, red_flags.
- **Section**: id, title, type (`questions`, `whiteboard` or `checklist`), minutes (map from format to minutes), prompt, interviewer_note (optional), hints (ordered), items (checklist items or follow ups), criterion_ids, materials (optional list), starting_scene (optional, whiteboard sections only).
- **Material**: kind (`code`, `link`, `image` or `file`), label, content or url (`code` needs content; `link`, `image` and `file` need url), audience (`candidate`, `interviewer` or `both`). Stimulus for a part, for example a code snippet to read or a PR link plus an interviewer only issue map. A `code` material can set `editable: true` (default false): the candidate can type notes and comments into it, the edits sync live to the interviewer and save with the session, and a reset puts back the original. Code is never executed. Items with audience `interviewer` are never returned by the candidate endpoint, and there is a test for that.
- **Criterion**: id, title, anchors (one description per scale level, all required), scope (a section id or `overall`).
- **Interviewer note**: optional text shown only in the interviewer console, above the follow-ups. Use it for instructions to the interviewer ("Pick two of the following", a script to read aloud), never for the candidate. The candidate endpoint never returns it. In a note, `[sections]` is filled with the titles of the sections that have criteria; other words in brackets, such as `[name]`, are left for the interviewer to fill in aloud.
- **Starting scene**: a list of Excalidraw elements (each an object with at least `id` and `type`, ids unique) loaded when a session's board for that section is first created. Use it for neutral scaffolding such as empty axes, never for answers.
- **Red flag**: id, text, optional section_id. If set, section_id must name a real section.

## Shape

How the template looks in its JSON file:

- `scale` is a list of levels, each with `value` and `label`. Leave it out to get the default.
- `formats` maps a format name to its `total_minutes`.
- A section's `minutes` maps each format name to that section's minutes.
- A criterion's `anchors` maps each scale value to its description. JSON keys are strings, so level 1 is `"1"`.
- `interviewer_note` can be left out.
- `hints`, `items`, `criterion_ids`, `materials` and `red_flags` can be left out and default to empty lists.

A small example with one section:

```json
{
  "id": "example",
  "name": "Example interview",
  "version": 1,
  "scale": [
    {"value": 1, "label": "Not yet"},
    {"value": 2, "label": "Meets"},
    {"value": 3, "label": "Strong"}
  ],
  "formats": {
    "75": {"total_minutes": 75},
    "90": {"total_minutes": 90}
  },
  "sections": [
    {
      "id": "sql",
      "title": "SQL",
      "type": "whiteboard",
      "minutes": {"75": 75, "90": 90},
      "prompt": "Find the top customer in each region.",
      "hints": ["Start with a GROUP BY."],
      "criterion_ids": ["query-design"],
      "materials": [
        {
          "kind": "code",
          "label": "Starter query",
          "content": "SELECT * FROM orders;",
          "audience": "candidate"
        }
      ]
    }
  ],
  "criteria": [
    {
      "id": "query-design",
      "title": "Query design",
      "anchors": {
        "1": "Can't get a working query",
        "2": "Correct query with a GROUP BY",
        "3": "Correct, explains the tradeoffs and edge cases"
      },
      "scope": "sql"
    }
  ],
  "red_flags": [
    {"id": "guesses", "text": "Guesses instead of saying not sure", "section_id": "sql"}
  ]
}
```

## Validation

Validation fails at load and in CI.

1. Ids are unique within each kind. Two sections cannot share an id, but a section and a criterion can.
2. The scale has at least two levels, and its values count up by one with no gaps or repeats (1, 2, 3 is fine; 1, 2, 4 and 3, 1, 2 are not).
3. Every criterion has an anchor for every scale level, and none for a level that is not on the scale.
4. Every `criterion_ids` entry exists. A section scoped criterion appears in that section's `criterion_ids` and nowhere else. `overall` criteria appear in no section and are scored once after the interview.
5. A criterion's scope and a red flag's section_id, when set, name a real section.
6. For each format, section minutes sum to `total_minutes`, every section has minutes for every format, and no section has minutes for a format the template does not define.
7. A `code` material has content. A `link`, `image` or `file` material has a url. Only a `code` material can be `editable`, and `editable` is `true` or `false` (not `"yes"` or `1`).
7a. Only a whiteboard section can have a `starting_scene`. Each element in it is an object with a non-empty text `id` and `type`, and ids are unique within the scene. Two sections can reuse an id. Elements are stored exactly as written.
8. A template has at least one section and at least one criterion.
9. Unknown fields (for example a typo like `minuts`) and unknown values (for example section type `essay`, audience `everyone` or material kind `video`) are rejected, not ignored.

When a template has several problems, the error lists all of them. Each message names the section, criterion, red flag or field it is about.

## Snapshots

A session stores a snapshot of its template, so editing a template never changes past sessions.

## Part types

Only three part types in v1. Add one only when an interview truly cannot be expressed with these.

## Where templates live

See [decision 0002](../decisions/0002-real-templates-stay-private.md).

- `templates/` holds fictional example templates only. CI validates every file there, and template tests run on them.
- Real templates live in a `templates` table in Postgres, one row per id and version, storing the validated JSON.
- At runtime the API reads templates only from this table, never from files.
- An import command reads JSON files from `templates/private/` (gitignored), or a folder passed to it, and validates each with `Template`. Each file is handled on its own: valid files are imported, and a file that is not valid JSON or fails validation is skipped and flagged.
- A file whose id and version is already in the table is skipped and flagged. When two files in one run share an id and version, both are skipped and flagged, since neither is clearly the intended one. The existing row is never changed. To change a template, bump its version and import again; old versions stay. Past sessions keep their snapshot.
- A flag names the file and the problem, and never prints template content (prompts, hints, anchors, material text or URLs).
- The command exits 0 when nothing was flagged, 1 when any file was flagged, and 2 when the folder does not exist. An empty folder imports nothing and exits 0.
- Session creation looks up the requested id and version in the table after checking interviewer authorization, and stores the snapshot with the session.
- The candidate endpoints are built from a dedicated schema: only the board, the current prompt, and materials marked `candidate` or `both`.
- An admin upload page comes after the MVP.
