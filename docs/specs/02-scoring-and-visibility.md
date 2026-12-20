# Spec 02: scoring and visibility

## Scoring

- One interviewer per session. There is no averaging and no per criterion agreement check.
- The interviewer scores each criterion with a level from the template's scale and a line of evidence. Scores save as they are typed, so a refresh loses nothing. Evidence can be saved before a level is picked.
- Total is the sum of the levels picked. The maximum is the number of criteria times the highest level on the scale, shown as for example 15 / 18, with how many criteria are scored. There are no bands in v1. We will decide what totals mean after the first interviews.
- Scoring always uses the session's template snapshot, so a new template version never changes an existing session.

## Submit and lock

- Submit needs every criterion (section and overall) to have a level and non-blank evidence, and "what they do well" to be written. Whitespace only counts as blank. Until then the console lists what is missing, grouped by part.
- Submitting locks the session. While locked, nothing the interviewer entered can change: scores, evidence, red flags and their notes, part notes, hints used, strengths, the recording link and the current part.
- A Chief can unlock a submitted session. The unlock is recorded as an event, and it clears the Chief decision, since the scores may change. The interviewer then submits again.

## Red flags and decision

- The interviewer can raise a red flag, with an optional note. A session with any red flag raised shows "Needs discussion" next to its total.
- The final decision (Strong, Maybe, Not yet) is entered by a Chief on a submitted session, with a short rationale that cannot be blank. It is separate from the total.

## Hints

All of a part's hints are shown to the interviewer at once. The interviewer marks each hint they give as used, and can unmark it. Hints used are recorded and shown on the scorecard under their part.

## Part notes

Each part has a private notes box for the interviewer, not tied to scoring. Notes save with the session and appear on the scorecard under their part. They are interviewer data, like evidence: never shown to the candidate.

## Time

Moving to a part ends the open part and starts the new one. Time per part is the sum of its spans, so returning to a part adds to it. Moving to wrap up or submitting ends the open part. The sidebar shows time spent with a rough target, for example "4:12 · ~12 min".

## Visibility

- An interviewer sees only sessions they ran. Chiefs see every session.
- Enforced server side in the policy module with tests. The UI hides data too.

## What they do well

The interviewer writes "what this candidate does well" before submitting. The scorecard shows it.

## Candidate identity

A session stores the candidate's name, an optional email, and its cycle. Only Chiefs and the session's interviewer can see them. They are never logged, and they are deleted with the cycle (see Retention).

## Recording

The session has an optional `recording_url`, set by the interviewer. It must be an http or https link. Minos stores the link only, with no upload or playback. It appears in the console and scorecard and is included in exports.

## Fairness across interviewers

Chiefs only: average total and level distribution per interviewer, so a lenient or harsh scorer is visible. Re-scoring a sample from recordings to calibrate is a later idea, not v1.

## Events

Recorded with timestamp and session (and, once sign-in exists, who did it):

- `part_started`, `part_ended`
- `hint_used`, `hint_unused`
- `red_flag_toggled`
- `score_submitted`, `score_unlocked`
- `decision_recorded`

Event data holds ids and numbers only (a section, criterion or red flag id, a hint number, on or off), never free text such as evidence or notes.

## Retention

Candidate data lives only in the session and the tables that belong to it, and deleting a cycle's sessions deletes all of it. Candidate data is deleted after a configurable period (default: end of the cycle). Aggregate counts can remain.
