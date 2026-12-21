"use client";

import dynamic from "next/dynamic";

// Excalidraw touches window, so it loads on the client only.
export const Board = dynamic(() => import("./board"), { ssr: false });

export const SavedBoard = dynamic(() => import("./board").then(m => m.SavedBoard), { ssr: false });
