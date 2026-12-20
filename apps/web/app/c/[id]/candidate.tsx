"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { CodeView } from "@/components/code-view";
import { Inline } from "@/components/inline";
import { api, type CandidateView } from "@/lib/api";

// Follows the interviewer's current part by polling. The API sends only the
// prompt and candidate materials: no rubric, hints, follow-ups or minutes.
export function CandidateScreen() {
  const { id } = useParams<{ id: string }>();
  const [view, setView] = useState<CandidateView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () =>
      api.candidate(id).then(
        (v) => {
          setView(v);
          setError(null);
        },
        (e: Error) => setError(e.message),
      );
    load();
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [id]);

  if (error) return <p className="p-8 text-clay">Lost connection to the interview. Retrying…</p>;
  if (!view) return <p className="p-8 font-plex">Loading…</p>;
  const { section } = view;
  if (!section) return <p className="p-8 font-serif text-2xl">Thanks. We&apos;re wrapping up.</p>;

  return (
    <div className="flex h-screen flex-col">
      <header className="flex items-baseline gap-6 border-b border-rule px-6 py-3">
        <h1 className="shrink-0 font-serif text-2xl">{section.title}</h1>
        <p className="flex-1 font-serif text-lg leading-snug">
          <Inline text={section.prompt} />
        </p>
      </header>
      <main className="flex-1 overflow-auto px-6 py-6">
        {section.materials.map((m) => (
          <section key={m.index} className="mx-auto mb-8 max-w-[1100px]">
            <p className="mb-2 font-plex text-xs uppercase tracking-widest">{m.label}</p>
            {m.kind === "code" ? (
              <CodeView value={m.content ?? ""} label={m.label} fontSize={20} />
            ) : (
              <a href={m.url ?? "#"} target="_blank" rel="noreferrer" className="underline">
                {m.url}
              </a>
            )}
          </section>
        ))}
      </main>
    </div>
  );
}
