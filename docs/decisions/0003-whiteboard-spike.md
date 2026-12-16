# 0003: Whiteboard relay spike

Status: Accepted

## Context

Spec 03 says Excalidraw sends changed elements over a FastAPI WebSocket, one in-memory room per session, with clients merging through Excalidraw's reconcile helper. Before building it for real, we tried the approach in a throwaway spike: one hardcoded room, no auth, no database. The code is on the `spike/whiteboard` branch and will not be merged.

The spike is about 50 lines of Python (`apps/api/app/spike_whiteboard.py`) and one client component (`apps/web/app/spike/board.tsx`). The server keeps the latest version of each element by id, relays changed elements to the other sockets, and sends the whole scene to anyone who connects. The client sends only elements whose version went up and merges incoming ones with `reconcileElements`.

## Findings

**Does sync work within about a second?** Yes, easily. With two Chrome tabs on one laptop, a rectangle drawn in one tab showed up in the other. Twenty scripted edits from tab B reached tab A in 4 to 14 ms each. The relay itself, measured with two script clients, takes about 0.1 ms. Network distance will dominate in real use, still far under a second.

**Does refresh restore the board?** Yes, while the API process is up. A refreshed tab got the full scene on connect and showed the latest version of the element. A server restart loses everything, which is why spec 03 already saves to Postgres.

**What broke or surprised us:**

1. **The server's conflict rule disagreed with Excalidraw's.** When two people edit the same element at the same version, Excalidraw keeps the one with the lower `versionNonce`. The first version of the server kept whichever arrived first. With the higher nonce arriving first, the server saved one value and one client kept the other forever, until someone edited that element again. Fixed in the spike by using the same rule on the server: higher version wins, and at an equal version the lower nonce wins. After the fix the server and both clients agreed.
2. **One bad message kills that connection.** A message missing `versionNonce` threw a `KeyError`, which closed that client's socket without telling the client. The real endpoint must validate each element (required fields, types, a size limit) and reject bad ones without dropping the connection. This matters more because the candidate is not a signed-in user.
3. **Incomplete elements get rewritten and sent back.** When a client received an element with missing fields, Excalidraw's `restoreElements` filled them in and bumped the version, so every open tab sent it back. It settled after one round, but it is another reason to reject incomplete elements on the server.
4. **Uvicorn needs a WebSocket library.** Our `uvicorn` install has none, so WebSocket requests fail. The spike ran with `uv run --with websockets` and did not touch `pyproject.toml`. The real feature needs a dependency: `websockets`, or `uvicorn[standard]`.
5. **Excalidraw must load on the client only.** It needs `next/dynamic` with `ssr: false` inside a client component, plus its own CSS import. Types needed one cast: `restoreElements` returns plain elements, and `reconcileElements` wants a branded "remote" type.
6. **Excalidraw adds weight.** Version 0.18.1 adds about 175 packages to the lockfile. Load it only on the board page.
7. **Local port clash.** Another project's Docker container listens on IPv6 port 8000, so `localhost:8000` reached it, not our API. The spike used `127.0.0.1`. Not a design issue, but worth knowing when debugging locally.

Not tested: two real people dragging the same shape at once (we tested the server rule with scripts instead), slow or lossy networks, reconnecting after the network drops, and images or files on the board.

## Decision

Spec 03's approach holds: relay changed elements through one in-memory room per session, merge with Excalidraw's reconcile on the client, and save the scene to Postgres. Add these to the spec and build:

- The server merges with the same rule as Excalidraw's reconcile (version, then lowest `versionNonce`), so the saved board matches what clients show.
- The server validates every incoming element and message size, and rejects bad input without closing the socket.
- The client reconnects on its own after a drop, and gets the full scene again on connect.
- Add `websockets` (or `uvicorn[standard]`) to the API. This needs approval as a new dependency.
- Load Excalidraw with `ssr: false` on the board page only.

## Consequences

- Spec 03 gets a short update with the merge rule, validation and reconnect before the real build.
- The real build needs two dependency approvals: `@excalidraw/excalidraw` for the web app and a WebSocket library for the API.
- v1 still runs on a single API instance. More than one instance would need a shared room, such as Postgres LISTEN/NOTIFY or Redis.
