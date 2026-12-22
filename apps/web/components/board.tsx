"use client";

// Live whiteboard, ported from the spike/whiteboard branch (decision 0003).

import "@excalidraw/excalidraw/index.css";
import "./board.css";

import {
  CaptureUpdateAction,
  Excalidraw,
  reconcileElements,
  restoreElements,
} from "@excalidraw/excalidraw";
import type {
  ExcalidrawElement,
  OrderedExcalidrawElement,
} from "@excalidraw/excalidraw/element/types";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import { useRef, useState } from "react";

import { Batcher, latestElements } from "@/lib/live-sync";
import { useRoom, type Room } from "./live";

type Message = { type: "scene" | "update"; elements: ExcalidrawElement[] };
type Update = { elements: ExcalidrawElement[] };
type RemoteElements = Parameters<typeof reconcileElements>[1];

export function SavedBoard({ elements }: { elements: Record<string, unknown>[] }) {
  return <>
    <p className="font-plex text-xs py-2">Read only</p>
    <div className="h-[520px] border border-rule">
      <Excalidraw viewModeEnabled initialData={{
        elements: restoreElements(elements as unknown as ExcalidrawElement[], null),
        scrollToContent: true,
      }} />
    </div>
  </>;
}

export default function Board(room: Room) {
  const [api, setApi] = useState<ExcalidrawImperativeAPI | null>(null);
  const known = useRef(new Map<string, number>());
  const frame = useRef<HTMLDivElement>(null);
  const [count, setCount] = useState(0);
  const { editable, send, status } = useRoom<Message, Update>(room, -1, (message, { ledger, send }) => {
    if (!api) return;
    let remote = restoreElements(message.elements, null);
    const full = message.type === "scene";
    if (full) {
      known.current.clear();
      // Joined: put back and resend whatever the server had not saved. The
      // version rules keep newer work from anyone else.
      const again = latestElements(ledger.unsaved());
      if (again.length) {
        remote = reconcileElements(remote, again as unknown as RemoteElements, api.getAppState());
        send({ elements: again });
      }
    }
    for (const element of remote) {
      const sent = known.current.get(element.id) ?? 0;
      known.current.set(element.id, Math.max(sent, element.version));
    }
    const elements = full ? remote : reconcileElements(
      api.getSceneElementsIncludingDeleted(), remote as unknown as RemoteElements, api.getAppState());
    api.updateScene({ elements, captureUpdate: CaptureUpdateAction.NEVER });
    setCount(elements.filter(e => !e.isDeleted).length);
    if (full && remote.length) api.scrollToContent(undefined, { fitToContent: true });
  }, !!api);

  // Excalidraw changes every frame while drawing. Send at most 20 updates
  // a second, and the final state as soon as the pointer is released.
  const [batch] = useState(() =>
    new Batcher<ExcalidrawElement>(elements => send({ elements }), 50));

  function onChange(elements: readonly OrderedExcalidrawElement[]) {
    if (!editable) return;
    const changed = elements.filter(e => (known.current.get(e.id) ?? -1) < e.version);
    if (!changed.length) return;
    for (const e of changed) known.current.set(e.id, e.version);
    batch.add(changed);
  }

  // Excalidraw has no public undo call, so the toolbar buttons press the
  // footer's own undo and redo, keeping its history rules.
  function press(kind: "undo" | "redo") {
    const button = frame.current?.querySelector<HTMLButtonElement>(`.${kind}-button-container button`);
    if (!button) throw new Error(`Excalidraw ${kind} button not found`);
    button.click();
  }

  return (
    <>
      <div className="flex justify-between font-plex text-xs py-2"><span>{status}</span>
        <span>{count} {count === 1 ? "shape" : "shapes"}</span>
      </div>
      <div ref={frame} className="h-[520px] border border-rule">
        <Excalidraw
          viewModeEnabled={!editable}
          excalidrawAPI={setApi}
          onChange={onChange}
          onPointerUp={() => batch.flush()}
          initialData={{
            appState: {
              viewBackgroundColor: "#fbf8f1",
              currentItemStrokeColor: "#1f1b16",
              currentItemRoughness: 0,
            },
          }}
          renderTopRightUI={() => !editable ? null : (
            <div className="flex gap-1 font-plex text-xs">
              <button onClick={() => press("undo")} title="Undo (Ctrl+Z)" className="min-h-9 border border-ink/40 bg-paper px-3">
                ↶ Undo
              </button>
              <button onClick={() => press("redo")} title="Redo (Ctrl+Shift+Z)" className="min-h-9 border border-ink/40 bg-paper px-3">
                Redo ↷
              </button>
            </div>
          )}
          UIOptions={{
            tools: { image: false },
            canvasActions: {
              changeViewBackgroundColor: false,
              clearCanvas: false,
              export: false,
              loadScene: false,
              saveAsImage: false,
              saveToActiveFile: false,
              toggleTheme: false,
            },
          }}
        />
      </div></>
  );
}
