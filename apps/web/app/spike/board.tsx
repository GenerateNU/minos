"use client";

import "@excalidraw/excalidraw/index.css";

import {
  CaptureUpdateAction,
  Excalidraw,
  reconcileElements,
  restoreElements,
} from "@excalidraw/excalidraw";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type {
  ExcalidrawElement,
  OrderedExcalidrawElement,
} from "@excalidraw/excalidraw/element/types";
import { useEffect, useRef, useState } from "react";

const URL = "ws://127.0.0.1:8000/spike/board";

type Message = { type: "scene" | "update"; elements: ExcalidrawElement[] };
type RemoteElements = Parameters<typeof reconcileElements>[1];

export default function Board() {
  const [api, setApi] = useState<ExcalidrawImperativeAPI | null>(null);
  const socket = useRef<WebSocket | null>(null);
  // Last version we sent or received per element, so we only send real changes.
  const known = useRef(new Map<string, number>());

  useEffect(() => {
    if (!api) return;
    const ws = new WebSocket(URL);
    socket.current = ws;
    ws.onmessage = (event) => {
      const message: Message = JSON.parse(event.data);
      const remote = restoreElements(message.elements, null);
      for (const element of remote) known.current.set(element.id, element.version);
      const merged = reconcileElements(
        api.getSceneElementsIncludingDeleted(),
        remote as unknown as RemoteElements,
        api.getAppState(),
      );
      api.updateScene({
        elements: merged,
        captureUpdate: CaptureUpdateAction.NEVER,
      });
      (window as unknown as { lastRemoteAt: number }).lastRemoteAt = performance.now();
    };
    (window as unknown as { excalidrawAPI: ExcalidrawImperativeAPI }).excalidrawAPI = api;
    return () => ws.close();
  }, [api]);

  function onChange(elements: readonly OrderedExcalidrawElement[]) {
    const ws = socket.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    const changed = elements.filter(
      (element) => (known.current.get(element.id) ?? -1) < element.version,
    );
    if (changed.length === 0) return;
    for (const element of changed) known.current.set(element.id, element.version);
    ws.send(JSON.stringify({ elements: changed }));
  }

  return (
    <Excalidraw
      excalidrawAPI={setApi}
      onChange={onChange}
    />
  );
}
