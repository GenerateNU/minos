"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Brand } from "@/components/brand";
import { LiveCode } from "@/components/live";
import { Board } from "@/components/board-loader";
import { CodeView } from "@/components/code-view";
import { Inline } from "@/components/inline";
import { api, type CandidateView } from "@/lib/api";

declare global {
  interface Window {
    takeCandidateToken?: () => string;
  }
}

// Follows the interviewer's current part by polling. The API sends only the
// prompt and candidate materials: no rubric, hints, follow-ups or minutes.
export function CandidateScreen({ preview = false }: { preview?: boolean }) {
  const { id } = useParams<{ id: string }>();
  const [view, setView] = useState<CandidateView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let token = "";

    async function load() {
      try {
        let data: CandidateView;
        if (preview) data = await api.candidate(id);
        else {
          const response = await fetch("/api/candidate/" + id, token ? {
            method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ token })
          } : {});
          if (response.status >= 400 && response.status < 500) {
            if (active) {
              setView(null);
              setError("Please ask the interviewer for a new link.");
            }
            return;
          }
          if (!response.ok) throw new Error("Connection lost");
          token = "";
          data = await response.json();
        }
        if (!active) return;
        setView(data);
        setError(null);
      } catch {
        if (active) setError("Lost connection. Retrying...");
      }
      if (active) timer = setTimeout(load, 1000);
    }
    queueMicrotask(() => {
      if (!active) return;
      token = window.takeCandidateToken?.() ?? "";
      void load();
    });
    return () => { active = false; clearTimeout(timer); };
  }, [id, preview]);

  if (error) return <p className="p-8 text-clay">{error}</p>;
  if (!view) return <p className="p-8 font-plex">Loading…</p>;
  const { section } = view;
  if (!section) return <p className="p-8 font-serif text-2xl">Thanks. We&apos;re wrapping up.</p>;

  return (
    <div className="flex h-screen flex-col">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-rule px-6 py-3 text-2xl">
        <Brand />
        <h1 className="font-serif">{section.title}</h1>
        <p className="grow basis-80 font-serif text-lg leading-snug">
          <Inline text={section.prompt} />
        </p>
      </header>
      <main key={section.id} className="flex-1 overflow-auto px-6 py-6">
        {section.materials.map((m) => (
          <section key={m.index} className="mx-auto mb-8 max-w-[1100px]">
            <p className="mb-2 font-plex text-xs uppercase tracking-widest">{m.label}</p>
            {m.editable ? <LiveCode room={{ id, part: section.id, candidate: !preview, readOnly: preview }} index={m.index} material={m} /> : m.kind === "code" ? (
              <CodeView value={m.content ?? ""} label={m.label} fontSize={20} />
            ) : (
              <a href={m.url ?? "#"} target="_blank" rel="noreferrer" className="underline">
                {m.url}
              </a>
            )}
          </section>
        ))}
        {section.type === "whiteboard" && <Board id={id} part={section.id} candidate={!preview} readOnly={preview} />}
      </main>
    </div>
  );
}
