# Manual test plan

Every PR adds its own checks here. Put them beside the flow they change. Give
the reviewer an action and an observable result. Update stale steps and link
the relevant sections from the PR's **How to check**. Leave boxes unchecked
in Git. Record failures with the role, step, expected result and actual result.

## Set up

- [ ] Follow [local Google sign-in](google-sign-in.md) using a disposable Docker
  Postgres database with migrations at head. Use test accounts and fictional
  candidates. Keep private links out of screenshots, recordings and issues.
- [ ] Import the current [seed library template](../templates/demo-seed-library.json).
  From apps/api with the local database selected, run
  `uv run --env-file .env python -m app.template_import ../../templates`.
  The importer skips existing versions. If an older copy lacks editable code,
  use a fresh local database. Existing interviews keep their original snapshot.
- [ ] Open [Minos](http://localhost:3000) in separate profiles for the first
  Chief and an Interviewer. Use a third, signed-out profile for the candidate.
  Keep a fourth clean profile available for link checks.

## Site icon

- [ ] In a private window, open the production Docker app. Check that the tab
  and sign-in heading show the clay Minos mark. Open `/icon.svg` directly and
  confirm the mark loads without a sign-in prompt.
- [ ] Sign in and click the mark beside Minos in the staff header. Confirm it
  takes you home.
- [ ] Start a fictional interview and open its candidate link in another
  browser. Check that the same mark and name appear beside the section title
  and that the prompt stays readable when you narrow the window.

## Sign-in and allowlist

- [ ] Cancel Google sign-in, then retry as the bootstrapped Chief. Check the
  email and role. Sign out and go Back. Staff data stays hidden. Sign in again.
- [ ] Try the Interviewer's Google account before approval. Minos refuses entry
  without revealing the allowlist. Use an account enabled for Google testing.
- [ ] As Chief, open **Staff**, enter the Interviewer's Google email, choose
  **Interviewer** and click **Add to allowlist**. Check the pending role and
  expiry about 14 days away. Adding the same email in different case fails.
- [ ] **Remove** the pending entry. Sign-in still fails. Add it again, sign in
  as the Interviewer and refresh Staff. The account appears once under
  **Active accounts** and the pending entry is gone.
- [ ] Sign out as Interviewer. As Chief, create a **Sign-in link** for that
  account. Open it in the Interviewer profile. Only **Continue** signs them in.
  Reusing it in a clean window fails. Issue another, click **Revoke link** in
  Staff and confirm it fails too. An unused link fails after 10 minutes.

## Cycles and homes

- [ ] With no cycles, **Start interview** is disabled. As Chief, open **Cycles**
  and create Spring Demo and Fall Demo. The first becomes active. A duplicate
  name fails. **Set active** on Fall Demo. Only Fall Demo is active.
- [ ] As Interviewer, refresh home. **Staff** and **Cycles** are absent.
  **Start interview** defaults to Fall Demo and lists both existing cycles.
- [ ] As Chief, start a 90-minute seed library interview for Casey Chen in
  Fall Demo. Check the planned times. The Interviewer cannot see Casey on
  home or open Casey's console by pasting its address.

## Interview flow and refresh

- [ ] As Interviewer, start a 75-minute seed library interview for Sam Rivera
  in Fall Demo. **Seed library orientation** opens, the timer runs and
  **Submit scorecard** is disabled. Missing items are grouped by part.
- [ ] As Chief, refresh **Sessions**. Both names and their interviewers appear.
  Switch to Spring Demo and check that both disappear. Sam remains on the
  Interviewer's home. Switch back to Fall Demo and open Sam's interview.
  The Chief can inspect it but cannot edit the Interviewer's scores.
- [ ] As Interviewer, enter evidence before picking a level for Visitor needs.
  Write a distinctive private note. Wait two seconds and refresh. Evidence,
  note, current part and elapsed time survive. Pick **Strong** for Visitor needs
  and **Meets** for Packet labels. Add evidence to both and refresh again.
- [ ] Open **Sort an incoming donation**. Score Inventory count and Sorting plan
  **Meets** with evidence. Toggle the unlabeled-packets flag off and on, leave
  it raised and add a note. Revisit orientation. Its elapsed time continues
  from the earlier visit and the sorting timer stops.

## Candidate link and privacy

- [ ] As Interviewer, choose **Create candidate link** and **Copy link**. Open
  it signed out. The prompt appears without Google sign-in. The secret
  disappears from the address bar. Refresh still works in that profile.
- [ ] Open the cleaned address in a fresh profile. It asks for a new link.
  Opening the staff console URL there reveals no interview data.
- [ ] Compare **Candidate view** with the real guest window. Neither shows
  Sam's identity, staff identity, notes, flags, scores, evidence, hints,
  follow-ups, timer targets or recording link.
- [ ] Move to **Sketch a seed shelf**. The guest follows without refreshing.
  Both see Sample packet labels. Only staff see Demo facilitator note.

## Live code and board sync

- [ ] Type a new line in the candidate editor. Each keystroke appears in the
  console with no visible delay. The Interviewer cannot type there. Clear all text,
  refresh and verify it stays empty. **Reset to original** restores the
  template text on both sides. Leave a new edit for the reconnect check.
- [ ] Draw a rectangle as the candidate. Add a label as the Interviewer.
  Move the rectangle, delete the label and refresh both windows. Both agree,
  including the deletion. Open Casey's shelf and verify Sam's work is absent.
- [ ] Draw a long freehand stroke as the candidate. The console follows the
  stroke smoothly and ends on exactly the same shape.
- [ ] Switch Sam to sorting. The board and editor disappear for the candidate.
  Return to the shelf. Both restore the saved work.
- [ ] Take the candidate browser offline in developer tools. Change the board
  and reset code as the Interviewer. Restore the network. The guest reconnects
  automatically and sees both changes. Restart the local API, wait for both
  windows to reconnect and check the saved work again.
- [ ] Type a word as the candidate and take the candidate offline straight
  away, then restore the network. The word is kept and reaches the console.
  Repeat, but reset the code as the Interviewer while the candidate is
  offline. The reset wins and the candidate sees "Some edits may not have
  saved."
- [ ] Draw a shape and within a second kill the API process (not a graceful
  stop) and start it again. After both windows reconnect the shape is there
  on both sides and after a refresh.

## Replace and revoke

- [ ] Open the same private link in two candidate windows. Create a replacement
  as Interviewer. Both old views lose access and the old link fails in a clean
  profile. The replacement shows the saved work.
- [ ] Open the replacement twice. As Chief, open Sam's console and click
  **Revoke link**. Both guests lose access, including an idle window. Staff
  remain connected. Reopening the revoked link fails.
- [ ] Repeat revocation as the Interviewer. Create a fresh link and leave the
  guest connected for submission. Add a distinctive final line of code.

## Submit, expiry and debrief

- [ ] On the shelf, mark a hint used, unmark it, then mark it again. Score
  Shelf layout **Strong** and Unknown packets **Not yet** with evidence.
  Open **Wrap up and overall**. The guest sees a wrap-up message.
- [ ] Score Demo summary **Meets** with evidence. Whitespace alone in
  **What they do well** keeps submission blocked. Add a strength. Try an
  invalid recording URL, click away and check the error. Replace it with
  `https://example.org/demo` and click away. The missing list clears.
- [ ] Return to the shelf, then click **Submit scorecard** while that part is
  current. Note the time. The guest can still read the last part but cannot
  draw, type or reset. Staff cannot change scores. **Saved work** opens the
  final board and code read only.
- [ ] Check **15 / 21**, **7 of 7 scored**, **Needs discussion**, one used
  hint, evidence, private notes, flag note, strength and recording link.
  Refresh. The same details remain. Chief home shows **Needs decision**.
- [ ] Keep the guest open without unlocking or revoking. Five minutes after
  submission the guest view clears. Refresh and reopen the private link in
  a clean profile. Both ask for a new link. Staff retain the scorecard.
- [ ] As Chief, select **Maybe**. A blank rationale blocks **Save decision**.
  Add a rationale, save and refresh. The decision persists and Chief home
  shows **Recorded**. The Interviewer has no decision or unlock controls.
- [ ] As Chief, click **Unlock for changes**. The previous decision clears.
  As Interviewer, reopen the console, edit evidence and create a fresh link.
  Open it as the candidate. Submit again, then unlock during the five-minute
  grace period. Guest access ends immediately and that link stays invalid.
  Resubmit and check the revised evidence and **Needs decision**.

## Candidate access and debrief review

- [ ] Before opening a fresh candidate link, block the app's external JavaScript
  files in developer tools but allow inline scripts. The fragment disappears
  even while the app cannot start. Unblock scripts and reopen the full link.
  In Network, reload, draw and type board text. All requests, including font
  requests, go to the Minos origin. Keep credentials out of any shared capture.
- [ ] Leave an interview in progress. Open its link immediately in one profile
  and an hour later in another. At hour 12 the first profile loses access while
  the second still works. Reopen the link at hour 13. At hour 24 even that
  newer cookie stops working and the link cannot be redeemed again.
- [ ] Submit from the shelf while the candidate is typing. An edit arriving
  after submission must leave the saved work unchanged. The guest still sees
  the final work read only until access expires.
- [ ] Open the scorecard directly in a fresh staff tab. In Network, expand,
  collapse and reopen saved work. It loads once, has no editing controls
  and opens no live room sockets. Ignore the development server's reload socket.
- [ ] Have a spare Chief and a different interviewer each share an interview.
  Demote the spare Chief. Their guest loses access and the original link fails.
  Have them sign in again as Interviewer and issue a fresh link. Disable them
  and verify the new link and open guest window also lose access. The other
  interviewer's guest stays connected throughout. The spare account must sign
  in again after demotion and cannot sign in after disablement. The original
  Chief has no self-disable or self-demote control.

## Checks with extra fixtures

- [ ] With a synthetic template containing two whiteboard parts with different
  starting scenes, clear one board and switch between them. Refresh. Each
  starts with its own scene and the cleared one stays empty. With two editable
  snippets, edit and reset one. The other stays unchanged.
- [ ] With an expired pending approval, check **Expired**, failed sign-in and
  **Re-add**. A new expiry appears and enrollment works.

## API checks behind the browser flow

Use Docker `TEST_DATABASE_URL` in apps/api. These checks exercise cases that
the normal controls cannot send.

- [ ] Run `uv run pytest tests/test_sessions.py -k "socket_scope or never_lock or database_errors_hide"`.
  Confirm missing and foreign origins, a cookie from another interview, the
  wrong part and staff-only materials all fail before any room data arrives.
  Invalid credentials must not lock a session. SQL parameter values stay hidden.
- [ ] Run `uv run pytest tests/test_board.py -k integers_are_bounded`. Confirm
  all five oversized integer cases fail validation without changing the scene.

## Staff role guidance

- [ ] Sign in as a Chief and open Staff. Check that Role defaults to
  Interviewer and the only other choice is Chief.
- [ ] Read the line below the picker. It should explain who can review all
  interviews and manage staff and cycles. Switch to Chief and back.
  Confirm the guidance remains visible and wraps on a narrow screen.
- [ ] Add a fictional Interviewer locally. Verify the pending entry shows
  Interviewer and the explanation stays visible after the form resets.

## Chief testing deployment

### Direct Render service review

- [ ] Open generate-minos in Render. Compare Settings with render.yaml.
  Verify one free Docker instance, main, After CI Checks Pass and
  `/api/health`. Leave the pending Blueprint unapproved.
- [ ] Compare the host in the [Google callback](ops/deploy.md#first-deploy)
  with the assigned URL and APP_ORIGIN. After Google setup confirm all
  five variable names are present without revealing secrets.

### Image and live checks

- [ ] Run Docker Desktop on Linux containers. From the repo root build with
  `docker build -t minos:smoke .`. Install the web dependencies and Playwright
  Chromium. With Node 24, Python 3.12 and OpenSSL on PATH, run
  `python ops/smoke.py`. Ports 3101 and 3443 must be free. Check idle, two
  rooms and post-restart memory. Stop above 400 MiB peak. Inspect the two
  image screenshots under `apps/web/e2e/screenshots/`.
- [ ] Follow the [deployment guide](ops/deploy.md). Open the public health
  URL and home. Verify API docs return 404. Sign in as the approved Chief.
  In browser storage check Secure, HttpOnly and SameSite=Lax without copying
  cookie values. Verify the active cycle and version 5 template selector.
- [ ] Before interview week rehearse with synthetic data. Open two interviews
  in separate windows and their candidate links in separate private contexts.
  Type different text and draw in each. Confirm each interviewer sees only
  their own edits. With approval and no other users, restart the service.
  Confirm reconnect without refresh, both saved drawings and text, then
  exchange another edit. Never record private prompts or links.
- [ ] Confirm automatic deploys are off before interviews.
  After the week verify CI passes before restoring After CI Checks Pass.

## v0.1.0 release docs

- [ ] Open the [README](../README.md). Check both seed library screenshots,
  follow the specs and deploy links and try the setup on a fresh local database.
- [ ] In Render, check the service runs exactly one instance, as the
  [deploy guide](ops/deploy.md) requires for live rooms.
- [ ] Walk through [rollback](ops/deploy.md#roll-back) without deploying.
  Check that a newer migration leads to a reviewed fix that keeps the schema.
- [ ] After merge, compare the full main and live Render SHAs before tagging.
  Check the tag resolves to that commit and the draft text matches the
  [changelog](../CHANGELOG.md). Leave the pre-release unpublished.

## Not saved warnings

- [ ] In the console, open DevTools, go offline and type a private note.
  "Not saved" names the private notes. Go online, then score a criterion. The
  warning stays. Type in the note again and the warning clears. Reload and
  check the note kept the latest text.
- [ ] Fill in everything and open the console in a second tab. Submit in the
  first tab, then click Submit in the second. It opens the same scorecard
  with no error.

## Backups

- [ ] Run E2E so `minos_e2e` holds made-up data, then back it up to a folder
  outside the repo. Check `BACKUP OK` and a `.dump` with a `.json` manifest.
- [ ] Restore it into a new local `minos_restore_test`. Check `RESTORE OK`,
  then restore again into the same database and check `RESTORE FAILED`.
- [ ] Back up with a wrong password and with `--out` inside the repo. Each
  prints `BACKUP FAILED` with a reason, leaves no file and never shows the
  password.
