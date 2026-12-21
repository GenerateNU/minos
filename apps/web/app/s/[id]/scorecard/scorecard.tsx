"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useChief } from "@/app/access";
import { LinkControls } from "@/components/live";
import { CodeView } from "@/components/code-view";
import { SavedBoard } from "@/components/board-loader";
import { Inline } from "@/components/inline";
import { api, clock, roman, type InterviewSession, type SavedRoom } from "@/lib/api";

const DECISIONS = [
  { value: "strong", label: "Strong" },
  { value: "maybe", label: "Maybe" },
  { value: "not_yet", label: "Not yet" },
] as const;

export function ScorecardView() {
  const chief = useChief();
  const { id } = useParams<{ id: string }>();
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [work, setWork] = useState<SavedRoom[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    queueMicrotask(async () => {
      if (!active) return;
      try {
        const [interview, saved] = await Promise.all([api.session(id), api.savedWork(id)]);
        if (active) {
          setSession(interview);
          setWork(saved);
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : "Could not load scorecard.");
      }
    });
    return () => { active = false; };
  }, [id]);

  if (!session) return <p className="p-8 font-plex">{error ?? "Loading…"}</p>;
  const { template, totals } = session;

  const label = (v: number) => (template.scale ?? []).find((l) => l.value === v)?.label ?? "";
  const flags = (template.red_flags ?? []).filter((f) => f.id in session.red_flags);
  // Each part with its criteria, notes and hints used, then the overall criteria.
  // Parts with nothing to show, like an unscored intro with no notes, are left out.
  const parts = [
    ...template.sections.map((s, i) => ({
      key: s.id,
      heading: `${roman(i + 1)} · ${s.title}`,
      time: `${clock(session.seconds[s.id] ?? 0)} · ~${s.minutes[session.format]} min`,
      criteria: template.criteria.filter((c) => c.scope === s.id),
      notes: session.notes[s.id]?.trim() ?? "",
      hints: (session.hints_used[s.id] ?? []).map((h) => h + 1),
    })),
    {
      key: "overall",
      heading: "Overall",
      time: "",
      criteria: template.criteria.filter((c) => c.scope === "overall"),
      notes: "",
      hints: [] as number[],
    },
  ].filter((p) => p.criteria.length > 0 || p.notes || p.hints.length > 0);

  return (
    <main className="mx-auto w-full max-w-[900px] px-8 py-12 text-lg">
      <p className="font-plex text-sm uppercase tracking-widest">
        Scorecard · {session.status === "submitted" ? "submitted" : "not submitted yet"}
      </p>
      <h1 className="font-serif text-5xl">{session.candidate_name}</h1>
      <p className="mt-1 font-plex text-sm">
        {template.name} v{template.version} · {session.format} min
      </p>
      <LinkControls id={id} create={false} />
      <hr className="my-6 border-ink" />
      {template.sections.map(part => {
        const saved = (index: number) => work.find(room =>
          room.section_id === part.id && room.material_index === index
        )?.content;
        const scene = saved(-1);
        const code = (part.materials ?? []).map((m, i) => {
          if (!m.editable || m.audience === "interviewer") return null;
          const text = saved(i);
          return <div key={i}>
            {m.label}
            <p className="font-plex text-xs py-2">Read only</p>
            <CodeView label={m.label} fontSize={16} value={typeof text === "string" ? text : m.content ?? ""} />
          </div>;
        });
        if (part.type !== "whiteboard" && !code.some(Boolean)) return null;
        return <details key={part.id} className="my-4">
          <summary className="cursor-pointer">Saved work / {part.title}</summary>
          {code}
          {part.type === "whiteboard" && <SavedBoard elements={Array.isArray(scene) ? scene : []} />}
        </details>;
      })}
      {error && (
        <p role="alert" className="mb-6 border-2 border-clay px-4 py-3 text-clay">
          {error}
        </p>
      )}

      {parts.map((part) => (
        <section key={part.key} className="mt-8">
          <h2 className="flex items-baseline justify-between border-b-2 border-ink pb-1">
            <span className="font-plex text-sm uppercase tracking-widest">{part.heading}</span>
            <span className="font-plex text-sm">{part.time}</span>
          </h2>
          <ol>
            {part.criteria.map((c) => {
              const s = session.scores[c.id];
              const level = s?.level ?? null;
              return (
                <li key={c.id} className="grid grid-cols-[7rem_1fr] gap-6 border-b border-rule py-5">
                  <div className="text-center">
                    <p className="font-serif text-5xl">{level ? roman(level) : "–"}</p>
                    <p className="font-plex text-sm">{level ? label(level) : "Not scored"}</p>
                  </div>
                  <div>
                    <p className="font-serif text-2xl">{c.title}</p>
                    {level && (
                      <p className="mt-1 text-base italic">
                        <Inline text={c.anchors[String(level)] ?? ""} />
                      </p>
                    )}
                    <p className="mt-2">{s?.evidence || <span className="text-ink/50">No evidence written</span>}</p>
                  </div>
                </li>
              );
            })}
          </ol>
          {(part.notes || part.hints.length > 0) && (
            <div className="mt-3 space-y-2 text-base">
              {part.hints.length > 0 && <p className="font-plex text-sm">Hints used: {part.hints.join(", ")}</p>}
              {part.notes && (
                <p className="whitespace-pre-wrap">
                  <span className="mr-2 font-plex text-xs uppercase tracking-widest">Notes</span>
                  {part.notes}
                </p>
              )}
            </div>
          )}
        </section>
      ))}

      <section className="mt-8 flex items-baseline justify-between border-y-2 border-ink py-4">
        <span className="font-plex text-sm uppercase tracking-widest">Total</span>
        <span className="font-serif text-4xl" data-testid="total">
          {totals.total} / {totals.max}
          <span className="ml-3 font-plex text-base">
            {totals.scored} of {totals.criteria} scored
          </span>
          {totals.needs_discussion && (
            <span className="ml-4 border-2 border-clay px-2 py-1 align-middle font-plex text-sm font-bold uppercase text-clay">
              ⚑ Needs discussion
            </span>
          )}
        </span>
      </section>

      <section className="mt-8">
        <h2 className="font-plex text-sm uppercase tracking-widest">Red flags</h2>
        {flags.length === 0 ? (
          <p className="mt-2">None raised.</p>
        ) : (
          <ul className="mt-2 space-y-1">
            {flags.map((f) => (
              <li key={f.id} className="text-clay">
                <span className="font-bold">⚑ {f.text}</span>
                {session.red_flags[f.id].note && <span className="ml-2">{session.red_flags[f.id].note}</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mt-8">
        <h2 className="font-plex text-sm uppercase tracking-widest">What they do well</h2>
        <p className="mt-2 whitespace-pre-wrap font-serif text-xl">{session.strengths || "Nothing written."}</p>
      </section>

      {session.recording_url && (
        <section className="mt-8">
          <h2 className="font-plex text-sm uppercase tracking-widest">Recording</h2>
          <a href={session.recording_url} target="_blank" rel="noreferrer" className="mt-2 block underline">
            {session.recording_url}
          </a>
        </section>
      )}

      {chief && session.status === "submitted" && (
        <ChiefDecision session={session} onChange={setSession} onError={setError} />
      )}
    </main>
  );
}

// The Chief's decision and unlock.
function ChiefDecision({
  session,
  onChange,
  onError,
}: {
  session: InterviewSession;
  onChange: (s: InterviewSession) => void;
  onError: (message: string) => void;
}) {
  const [decision, setDecision] = useState<(typeof DECISIONS)[number]["value"]>(session.decision ?? "maybe");
  const [rationale, setRationale] = useState(session.decision_rationale ?? "");

  function run(request: Promise<InterviewSession>) {
    request.then(onChange, (e: Error) => onError(e.message));
  }

  return (
    <section className="mt-10 border-t-2 border-ink pt-4">
      <h2 className="font-plex text-sm uppercase tracking-widest">Chief decision</h2>
      {session.decision && (
        <p className="mt-2 font-serif text-2xl" data-testid="decision">
          {DECISIONS.find((d) => d.value === session.decision)?.label}: {session.decision_rationale}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <select
          aria-label="Decision"
          value={decision}
          onChange={(e) => setDecision(e.target.value as typeof decision)}
          className="min-h-11 border border-ink/40 bg-transparent px-3"
        >
          {DECISIONS.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
        </select>
        <input
          aria-label="Rationale"
          value={rationale}
          onChange={(e) => setRationale(e.target.value)}
          placeholder="Short rationale"
          className="min-h-11 flex-1 border border-ink/40 bg-transparent px-3"
        />
        <button
          type="button"
          onClick={() => run(api.setDecision(session.id, { decision, rationale }))}
          disabled={!rationale.trim()}
          className="min-h-11 bg-ink px-4 font-plex text-sm text-paper disabled:opacity-40"
        >
          Save decision
        </button>
        <button
          type="button"
          onClick={() => run(api.unlock(session.id))}
          className="min-h-11 border border-ink px-4 font-plex text-sm"
        >
          Unlock for changes
        </button>
      </div>
    </section>
  );
}
