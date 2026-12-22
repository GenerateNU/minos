"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { call, type Material } from "@/lib/api";
import { Ledger, textToResend } from "@/lib/live-sync";
import { CodeView } from "./code-view";

export type Room = { id: string; part: string; candidate?: boolean; readOnly?: boolean };

const UNSAVED = "Some edits may not have saved.";

// One live room socket (spec 03). The server acknowledges each update as
// applied, reports it saved after its commit, and pushes access changes.
// Unsaved updates survive a reconnect so the component can resend them.
type Tools<U> = { ledger: Ledger<U>; send: (data: U) => void; warn: (text: string) => void };

export function useRoom<T, U>({ id, part, candidate, readOnly }: Room, index: number,
  receive: (message: T, tools: Tools<U>) => void, ready = true) {
  const socket = useRef<WebSocket | null>(null);
  const ledger = useRef(new Ledger<U>());
  const live = useRef(false);
  const [editable, setEditable] = useState(false);
  const [status, setStatus] = useState("Connecting...");
  const [warning, setWarning] = useState("");
  // Stable, so components can hand it to a batcher once.
  const [send] = useState(() => (data: U) => {
    const ws = socket.current;
    if (!live.current || ws?.readyState !== WebSocket.OPEN) return;
    setWarning("");
    ledger.current.sent(data);
    ws.send(JSON.stringify(data));
  });
  const handle = useEffectEvent((message: T) =>
    receive(message, { ledger: ledger.current, send, warn: setWarning }));
  const role = candidate ? "candidate" : "staff";
  useEffect(() => {
    if (!ready) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let delay = 500;
    function allow(value: boolean) {
      live.current = value && !readOnly;
      setEditable(live.current);
      setStatus(live.current ? "Live" : "Read only");
    }
    function connect() {
      const url = new URL(`/api/live/${role}/${id}/${encodeURIComponent(part)}/${index}`, location.origin);
      url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(url);
      socket.current = ws;
      ws.onmessage = event => {
        if (stopped) return;
        const msg = JSON.parse(event.data);
        if (msg.error) {
          ledger.current.clear();
          setWarning(msg.error);
          return;
        }
        if ("ack" in msg) return ledger.current.acked(msg.ack);
        if ("saved" in msg) return ledger.current.saved(msg.saved);
        if ("editable" in msg) allow(msg.editable);
        delay = 500;
        // A bare access change carries nothing else.
        if (Object.keys(msg).some(key => key !== "editable")) handle(msg);
      };
      ws.onclose = event => {
        if (stopped) return;
        live.current = false;
        setEditable(false);
        ledger.current.reconnected();
        if (event.code >= 4400 && event.code <= 4499) {
          if (ledger.current.unsaved().length) setWarning(UNSAVED);
          setStatus("Access ended");
          if (!candidate && event.code === 4401) location.replace("/");
          return;
        }
        setStatus("Reconnecting...");
        timer = setTimeout(connect, delay);
        delay = Math.min(10000, delay * 2);
      };
    }
    queueMicrotask(() => { if (!stopped) connect(); });
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket.current?.close();
    };
  }, [role, id, part, index, ready, readOnly, candidate]);

  return { editable, send, status: warning ? status + " / " + warning : status };
}

type CodeMessage = { text: string; editable?: boolean };

export function LiveCode({ room, index, material }: { room: Room; index: number; material: Material }) {
  const [text, setText] = useState(material.content ?? "");
  const { editable, send, status } = useRoom<CodeMessage, { text: string } | { type: "reset" }>(
    room, index, (msg, { ledger, send, warn }) => {
      const typed = ledger as Ledger<{ text: string }>;
      if (msg.editable === undefined) {
        // Older acknowledgements must not move the cursor during fast typing.
        if (!ledger.unacked()) setText(msg.text);
        return;
      }
      // Joined: resend typing the server never saved, unless it was replaced.
      const again = textToResend(msg.text, typed);
      if (again !== null) {
        setText(again);
        send({ text: again });
        return;
      }
      if (typed.unsaved().some(u => u.text !== msg.text)) warn(UNSAVED);
      typed.clear();
      setText(msg.text);
    });
  return <>
    <div className="flex items-center justify-between font-plex text-xs">
      <span>{status}</span>
      {!room.readOnly && <button className="min-h-11 underline disabled:opacity-50"
        disabled={!editable || text === material.content} onClick={() => send({ type: "reset" })}>
        Reset to original
      </button>}
    </div>
    <CodeView value={text} label={material.label} fontSize={16} editable={room.candidate && editable}
      onChange={text => { setText(text); send({ text }); }} />
  </>;
}

export function LinkControls({ id, create }: { id: string; create: boolean }) {
  const [url, setUrl] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function change(issue: boolean) {
    setBusy(true);
    setMessage("");
    setUrl("");
    try {
      const path = `/sessions/${id}/candidate-link`;
      if (issue) setUrl((await call<{ url: string }>("POST", path)).url);
      else {
        await call("DELETE", path);
        setMessage("Link revoked");
      }
    } catch {
      setMessage("Link change failed. Try again.");
    } finally {
      setBusy(false);
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setUrl("");
      setMessage("Link copied");
    } catch {
      setMessage("Select and copy the link manually.");
    }
  }

  return <span className="flex items-center gap-3 text-sm">
    {create && !url && <button className="min-h-11 underline" disabled={busy} onClick={() => change(true)}
      title="Replaces any existing link">Create candidate link</button>}
    {url && <>
      <input aria-label="Private candidate link" readOnly value={url} onFocus={e => e.target.select()} className="w-44 border border-rule p-2" />
      <button className="min-h-11 underline" onClick={copy}>Copy link</button>
    </>}
    <button className="min-h-11 underline" disabled={busy} onClick={() => change(false)}>Revoke link</button>
    <span role="status">{message}</span>
  </span>;
}
