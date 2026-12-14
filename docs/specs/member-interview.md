# Spec: member interview template

The structure of the member interview. The real template, with its challenge, anchors and expected answers, stays outside the repo (see [decision 0002](../decisions/0002-real-templates-stay-private.md)). The public [example template](../../templates/member-example.json) follows this structure with fictional content and no expected answers. Tests run on the example and check structure only, never challenge text, so the challenge can be swapped each cycle.

## Format and scale

- One format, `60`, with 60 total minutes. No ranges.
- The default scale: 1 Not yet, 2 Meets, 3 Strong.

## Sections

In this order:

| Section id | Type | Minutes | Scores |
|---|---|---|---|
| intro | questions | 3 | none |
| read_the_code | questions | 12 | code_comprehension |
| graph_it | whiteboard | 13 | data_reasoning |
| walkthrough | questions | 13 | project_depth |
| behavioral | questions | 12 | teamwork |
| candidate_questions | questions | 7 | none |

- `read_the_code` has at least one `code` material with audience `candidate`: the snippet the candidate reads.
- `read_the_code` and `graph_it` each have at least one hint, revealed in order.
- Follow-up questions go in each section's `items`. An expected answer goes in the same item, after the question. Items are shown to the interviewer only.

## Criteria

- Section scored: code_comprehension, data_reasoning, project_depth, teamwork, as in the table.
- Scored overall, once after the interview: communication and coachability.

## Red flags

At least one red flag applies to the whole interview (no section).

## Swapping the challenge

The challenge is the content of `read_the_code` and `graph_it`: the code material, prompts, items, hints, and the anchors for code_comprehension and data_reasoning. To swap it, copy the template, bump its version, replace those fields and import it. Past sessions keep their snapshot, so old scorecards do not change.
