"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { call, type Material } from "@/lib/api";
import { CodeView } from "./code-view";

export type Room = { id: string; part: string; candidate?: boolean; readOnly?: boolean };

export function useRoom<T>({ id, part, candidate, readOnly }: Room, index: number,
  receive: (message: T, pending: number) => void, ready = true) {
  const socket = useRef<WebSocket | null>(null);
  const pending = useRef(0);
  const [editable, setEditable] = useState(false);
  const [status, setStatus] = useState("Connecting...");
  const [warning, setWarning] = useState("");
  const handle = useEffectEvent(receive);
  const role = candidate ? "candidate" : "staff";
  useEffect(() => {
    if (!ready) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let delay = 500;
    function connect() {
      const url = new URL(`/api/live/${role}/${id}/${encodeURIComponent(part)}/${index}`, location.origin);
      url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(url);
      socket.current = ws;
      ws.onmessage = event => {
        if (stopped) return;
        const msg = JSON.parse(event.data);
        if (msg.error) {
          pending.current = 0;
          setWarning(msg.error);
          return;
        }
        if (msg.ack) pending.current = Math.max(0, pending.current - 1);
        delay = 500;
        handle(msg, pending.current);
        setEditable(msg.editable && !readOnly);
        setStatus(msg.editable && !readOnly ? "Live" : "Read only");
      };
      ws.onclose = event => {
        if (stopped) return;
        setEditable(false);
        if (pending.current) setWarning("Some edits may not have saved.");
        pending.current = 0;
        if (event.code >= 4400 && event.code <= 4499) {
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
      pending.current = 0;
    };
  }, [role, id, part, index, ready, readOnly, candidate]);

  function send(data: unknown) {
    const ws = socket.current;
    if (!editable || ws?.readyState !== WebSocket.OPEN) return;
    pending.current++;
    setWarning("");
    ws.send(JSON.stringify(data));
  }
  return { editable, send, status: warning ? status + " / " + warning : status };
}

export function LiveCode({ room, index, material }: { room: Room; index: number; material: Material }) {
  const [text, setText] = useState(material.content ?? "");
  const { editable, send, status } = useRoom<{ text: string }>(room, index, (msg, pending) => {
    // Older acknowledgements must not move the cursor during fast typing.
    if (!pending) setText(msg.text);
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
