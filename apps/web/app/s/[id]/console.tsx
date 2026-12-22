"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { LiveCode, LinkControls } from "@/components/live";
import { Board } from "@/components/board-loader";
import { CodeView } from "@/components/code-view";
import { Inline } from "@/components/inline";
import {
  api,
  ApiError,
  clock,
  roman,
  type Criterion,
  type InterviewSession,
  type Material,
  type RedFlag,
} from "@/lib/api";

// The step after the last part, where overall criteria are scored.
const WRAP_UP = "__wrap_up";
// Typing saves after this pause, so every keystroke isn't a request.
const SAVE_AFTER_MS = 500;

type Drafts = {
  evidence: Record<string, string>;
  notes: Record<string, string>;
  flagNotes: Record<string, string>;
  strengths: string;
  recording: string;
};

export function Console() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [session, setSession] = useState<InterviewSession | null>(null);
  // Seconds since the session last came from the API, to count the open part.
  const [openFor, setOpenFor] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);
  // Changes that failed to save, by what changed. Only a save of the same
  // change clears one, so saving something else never hides it.
  const [failed, setFailed] = useState<Record<string, string>>({});
  const [step, setStep] = useState("");
  const [drafts, setDrafts] = useState<Drafts | null>(null);
  const [trayOpen, setTrayOpen] = useState(true);
  const pending = useRef(new Map<string, { timer: ReturnType<typeof setTimeout>; run: () => Promise<void> }>());

  function show(next: InterviewSession) {
    setSession(next);
    setOpenFor(0);
  }

  function saved(changes: string[]) {
    setFailed((f) => Object.fromEntries(Object.entries(f).filter(([c]) => !changes.includes(c))));
  }

  function fail(change: string, e: unknown) {
    setFailed((f) => ({ ...f, [change]: (e as Error).message }));
  }

  // The first change is the one being made. A request that also sends the
  // latest value of other fields saves those too.
  function apply(request: Promise<InterviewSession>, ...changes: string[]): Promise<void> {
    return request.then(
      (next) => {
        show(next);
        saved(changes);
      },
      (e) => fail(changes[0], e),
    );
  }

  // Saves typed text after a pause. One pending save per field.
  function saveLater(change: string, request: () => Promise<InterviewSession>) {
    const waiting = pending.current.get(change);
    if (waiting) clearTimeout(waiting.timer);
    const run = () => {
      pending.current.delete(change);
      return apply(request(), change);
    };
    pending.current.set(change, { timer: setTimeout(run, SAVE_AFTER_MS), run });
  }

  async function flush() {
    const waiting = [...pending.current.values()];
    for (const w of waiting) clearTimeout(w.timer);
    await Promise.all(waiting.map((w) => w.run()));
  }

  useEffect(() => {
    api.session(id).then((s) => {
      show(s);
      setStep(s.current_section_id ?? WRAP_UP);
      setDrafts({
        evidence: Object.fromEntries(Object.entries(s.scores).map(([k, v]) => [k, v.evidence])),
        notes: { ...s.notes },
        flagNotes: Object.fromEntries(Object.entries(s.red_flags).map(([k, v]) => [k, v.note])),
        strengths: s.strengths,
        recording: s.recording_url ?? "",
      });
    }, (e: Error) => setLoadError(e.message));
  }, [id]);

  useEffect(() => {
    const timer = setInterval(() => setOpenFor((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  if (loadError) return <p className="p-8 text-clay">{loadError}</p>;
  if (!session || !drafts) return <p className="p-8 font-plex">Loading…</p>;

  const { template } = session;
  const locked = !session.can_edit || session.status === "submitted";
  const sections = template.sections;
  const section = sections.find((s) => s.id === step);
  const spent = (sectionId: string) =>
    (session.seconds[sectionId] ?? 0) +
    (!locked && sectionId === session.current_section_id ? openFor : 0);
  const totalSeconds = sections.reduce((sum, s) => sum + spent(s.id), 0);
  const totalPlanned = template.formats[session.format].total_minutes;

  function go(next: string) {
    setStep(next);
    if (!locked) apply(api.setCurrent(id, next === WRAP_UP ? null : next), "Part change");
  }

  function edit<K extends keyof Drafts>(key: K, value: Drafts[K]) {
    setDrafts((d) => (d ? { ...d, [key]: value } : d));
  }

  async function submit() {
    await flush();
    try {
      try {
        await api.submit(id);
      } catch (e) {
        // A lost response can hide a submit that went through. The API
        // refuses a second one, so open the scorecard if it is submitted.
        const refused = e instanceof ApiError && e.status === 409;
        if (!refused || (await api.session(id)).status !== "submitted") throw e;
      }
      saved(["Submit"]);
      router.push(`/s/${id}/scorecard`);
    } catch (e) {
      fail("Submit", e);
    }
  }

  const trayCriteria = template.criteria.filter((c) =>
    section ? c.scope === section.id : c.scope === "overall",
  );
  const trayFlags = (template.red_flags ?? []).filter((f) =>
    section ? f.section_id === section.id : !f.section_id,
  );
  const stepIds = [...sections.map((s) => s.id), WRAP_UP];
  const next = stepIds[stepIds.indexOf(step) + 1];
  const missing = session.missing.map((m) => ({
    step: m.section_id ?? WRAP_UP,
    title: sections.find((s) => s.id === m.section_id)?.title ?? "Wrap up",
    parts: describeMissing(m.items, template.criteria),
  }));
  const submitButton = (
    <button
      onClick={submit}
      disabled={locked || missing.length > 0}
      className="min-h-11 bg-clay px-5 font-plex text-sm text-paper disabled:cursor-not-allowed disabled:opacity-40"
    >
      Submit scorecard
    </button>
  );

  return (
    <div className="grid h-screen grid-cols-[300px_1fr] grid-rows-[auto_1fr_auto]">
      <header className="col-span-2 flex items-center justify-between border-b border-rule px-6 py-3">
        <span className="font-serif text-xl">
          {template.name}
          <span className="ml-3 font-plex text-sm">{session.candidate_name}</span>
        </span>
        <span className="flex items-center gap-6 font-plex text-sm">
          <LinkControls key={step} id={id} create={!locked} />
          <a href={`/preview/${id}`} target="_blank" className="underline">
            Candidate view ↗
          </a>
          <span className={totalSeconds > totalPlanned * 60 ? "font-bold text-clay" : ""}>
            {clock(totalSeconds)} · ~{totalPlanned} min
          </span>
        </span>
      </header>

      <fieldset disabled={locked} className="contents">
        <nav className="min-h-0 overflow-auto border-r border-rule">
          <ol>
            {sections.map((s, i) => {
              const planned = s.minutes[session.format];
              const over = spent(s.id) > planned * 60;
              return (
                <li key={s.id}>
                  <button
                    type="button"
                    onClick={() => go(s.id)}
                    className={`flex min-h-14 w-full items-baseline gap-3 border-b border-rule px-4 py-3 text-left ${
                      s.id === step ? "bg-ink text-paper" : ""
                    }`}
                  >
                    <span className="w-8 shrink-0 font-serif text-lg">{roman(i + 1)}</span>
                    <span className="flex-1">
                      <span className="block whitespace-nowrap text-[15px]">{s.title}</span>
                      <span className={`font-plex text-xs ${over ? "font-bold underline" : ""}`}>
                        {clock(spent(s.id))} · ~{planned} min
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
            <li>
              <button
                type="button"
                onClick={() => go(WRAP_UP)}
                className={`flex min-h-14 w-full items-baseline gap-3 px-4 py-3 text-left ${
                  step === WRAP_UP ? "bg-ink text-paper" : ""
                }`}
              >
                <span className="w-8 font-serif text-lg">∎</span>
                <span className="flex-1">Wrap up and overall</span>
              </button>
            </li>
          </ol>
        </nav>

        <main className="min-h-0 overflow-auto px-10 pt-8 pb-16">
          {locked && (
            <p className="mb-6 border-2 border-ink px-4 py-3">
              {session.status === "submitted" ? "Submitted and locked." : "Read only."}{" "}
              <a href={`/s/${id}/scorecard`} className="underline">
                Open the scorecard
              </a>
            </p>
          )}
          {Object.keys(failed).length > 0 && (
            <div role="alert" className="mb-6 border-2 border-clay px-4 py-3 text-clay">
              {Object.entries(failed).map(([change, message]) => (
                <p key={change}>
                  Not saved: {change} ({message})
                </p>
              ))}
            </div>
          )}
          {section ? (
            <article className="max-w-[1600px]">
              <p className="font-plex text-xs uppercase tracking-widest">
                {roman(sections.indexOf(section) + 1)} · {section.type} ·{" "}
                {section.minutes[session.format]} min planned
              </p>
              <h2 className="mt-1 font-serif text-3xl">{section.title}</h2>
              <p className="mt-4 font-serif text-2xl leading-snug">
                <Inline text={section.prompt} />
              </p>

              {section.interviewer_note && (
                <Block title="Interviewer note · not shown to the candidate">
                  <p className="max-w-[70rem] text-lg leading-relaxed">
                    <Script
                      text={section.interviewer_note.replaceAll(
                        "[sections]",
                        listWords(
                          sections
                            .filter((s) => template.criteria.some((c) => c.scope === s.id))
                            .map((s) => s.title),
                        ),
                      )}
                    />
                  </p>
                </Block>
              )}

              {(section.materials ?? []).map((m, i) => (
                m.editable && m.audience !== "interviewer" ?
                  <Block key={section.id + i} title={m.label}>
                    <LiveCode room={{ id, part: section.id, readOnly: locked }} material={m} index={i} />
                  </Block> : <MaterialBlock key={i} material={m} />
              ))}

              {section.type === "whiteboard" && (
                <Block title="Whiteboard">
                  <Board key={section.id} id={id} part={section.id} readOnly={locked} />
                </Block>
              )}

              {(section.items ?? []).length > 0 && (
                <Block title="Follow-ups">
                  <ol className="list-decimal space-y-2 pl-5">
                    {(section.items ?? []).map((item) => (
                      <li key={item}>
                        <Inline text={item} />
                      </li>
                    ))}
                  </ol>
                </Block>
              )}

              {(section.hints ?? []).length > 0 && (
                <Block
                  title={`Hints · ${(session.hints_used[section.id] ?? []).length} of ${(section.hints ?? []).length} used`}
                >
                  <ol className="space-y-2">
                    {(section.hints ?? []).map((h, i) => {
                      const used = (session.hints_used[section.id] ?? []).includes(i);
                      return (
                        <li key={h} className="flex items-baseline gap-4">
                          <span className="w-6 shrink-0 font-plex text-sm">{i + 1}.</span>
                          <span className="flex-1">
                            <Inline text={h} />
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              apply(api.setHint(id, section.id, i, !used), `Hint ${i + 1} in ${section.title}`)
                            }
                            aria-pressed={used}
                            className={`min-h-9 shrink-0 border px-3 font-plex text-xs ${
                              used ? "border-ink bg-ink text-paper" : "border-rule"
                            }`}
                          >
                            {used ? "✓ Used" : "Mark used"}
                          </button>
                        </li>
                      );
                    })}
                  </ol>
                </Block>
              )}

              <Block title="Private notes · not scored, kept with the session">
                <textarea
                  aria-label="Private notes"
                  value={drafts.notes[section.id] ?? ""}
                  onChange={(e) => {
                    const text = e.target.value;
                    edit("notes", { ...drafts.notes, [section.id]: text });
                    saveLater(`Private notes in ${section.title}`, () => api.setNotes(id, section.id, text));
                  }}
                  rows={4}
                  className="w-full border border-rule bg-transparent p-3"
                  placeholder="Anything worth remembering from this part"
                />
              </Block>
            </article>
          ) : (
            <article className="max-w-[1600px]">
              <h2 className="font-serif text-3xl">Wrap up</h2>
              <p className="mt-2">Score the overall criteria in the tray, note strengths, then submit.</p>
              <Block title="What they do well">
                <textarea
                  aria-label="What they do well"
                  value={drafts.strengths}
                  onChange={(e) => {
                    const text = e.target.value;
                    edit("strengths", text);
                    saveLater("What they do well", () => api.setStrengths(id, text));
                  }}
                  rows={4}
                  className="w-full border border-rule bg-transparent p-3"
                  placeholder="Strengths to carry into the debrief"
                />
              </Block>
              <Block title="Recording link (optional)">
                <input
                  aria-label="Recording link"
                  value={drafts.recording}
                  onChange={(e) => edit("recording", e.target.value)}
                  onBlur={() => apply(api.setRecording(id, drafts.recording.trim() || null), "Recording link")}
                  placeholder="https://"
                  className="min-h-11 w-full border border-rule bg-transparent px-3"
                />
              </Block>
            </article>
          )}
        </main>

        <footer className="col-span-2 max-h-[48vh] overflow-auto border-t-2 border-ink px-6 py-3">
          <div className="mb-2 flex items-center gap-4">
            <button
              type="button"
              onClick={() => setTrayOpen((o) => !o)}
              className="min-h-11 font-plex text-xs uppercase tracking-widest"
              aria-expanded={trayOpen}
            >
              {trayOpen ? "▾ Hide scores" : "▸ Show scores"}
            </button>
            {missing.length > 0 && (
              <span className="order-last ml-auto text-xs" data-testid="before-submit">
                Before submit:{" "}
                {missing.map((g, i) => (
                  <span key={g.step}>
                    {i > 0 && " · "}
                    <button
                      type="button"
                      onClick={() => go(g.step)}
                      className="underline decoration-rule underline-offset-2"
                    >
                      {g.title}
                    </button>
                    : {g.parts.join(", ")}
                  </span>
                ))}
              </span>
            )}
            {!trayOpen && (
              <span className="flex flex-1 gap-6 font-plex text-sm">
                {trayCriteria.map((c) => (
                  <span key={c.id}>
                    {c.title}: {session.scores[c.id]?.level ? roman(session.scores[c.id].level ?? 0) : "–"}
                  </span>
                ))}
              </span>
            )}
          </div>
          <div className={`flex flex-wrap items-start gap-8 ${trayOpen ? "" : "hidden"}`}>
            {trayCriteria.length === 0 && <p className="font-plex text-sm">Nothing to score in this part.</p>}
            {trayCriteria.map((c) => (
              <ScoreRow
                key={c.id}
                criterion={c}
                levels={template.scale ?? []}
                level={session.scores[c.id]?.level ?? null}
                evidence={drafts.evidence[c.id] ?? ""}
                onLevel={(level) =>
                  apply(
                    api.setScore(id, c.id, level, drafts.evidence[c.id] ?? ""),
                    `${c.title} level`,
                    `${c.title} evidence`,
                  )
                }
                onEvidence={(text) => {
                  edit("evidence", { ...drafts.evidence, [c.id]: text });
                  const level = session.scores[c.id]?.level ?? null;
                  saveLater(`${c.title} evidence`, () => api.setScore(id, c.id, level, text));
                }}
              />
            ))}
            <FlagList
              flags={trayFlags}
              raised={session.red_flags}
              notes={drafts.flagNotes}
              toggle={(f) =>
                apply(
                  api.setRedFlag(id, f.id, !(f.id in session.red_flags), drafts.flagNotes[f.id] ?? ""),
                  `Red flag "${f.text}"`,
                  `Note on "${f.text}"`,
                )
              }
              onNote={(f, note) => {
                edit("flagNotes", { ...drafts.flagNotes, [f.id]: note });
                saveLater(`Note on "${f.text}"`, () => api.setRedFlag(id, f.id, true, note));
              }}
            />
            <div className="ml-auto flex gap-3 self-end">
              {next && (
                <button
                  type="button"
                  onClick={() => go(next)}
                  className="min-h-11 border border-ink px-4 font-plex text-sm"
                >
                  Next part →
                </button>
              )}
              {submitButton}
            </div>
          </div>
        </footer>
      </fieldset>
    </div>
  );
}

// Turns "criterion.level" ids into words. A part with one criterion just says
// "level, evidence"; with several, each criterion is named.
function describeMissing(items: string[], criteria: Criterion[]): string[] {
  const byCriterion = new Map<string, string[]>();
  const other: string[] = [];
  for (const item of items) {
    const [criterionId, field] = item.split(".");
    if (field) byCriterion.set(criterionId, [...(byCriterion.get(criterionId) ?? []), field]);
    else other.push(item === "strengths" ? "what they do well" : item);
  }
  const title = (cid: string) => criteria.find((c) => c.id === cid)?.title ?? cid;
  const named =
    byCriterion.size === 1 && other.length === 0
      ? [...byCriterion.values()][0]
      : [...byCriterion].map(([cid, fields]) => `${title(cid)} ${fields.join(" and ")}`);
  return [...named, ...other];
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-8 border-t border-rule pt-3">
      <h3 className="mb-3 font-plex text-xs uppercase tracking-widest">{title}</h3>
      {children}
    </section>
  );
}

function MaterialBlock({ material }: { material: Material }) {
  const who = material.audience === "interviewer" ? "Interviewer only" : "Candidate sees this";
  return (
    <Block title={`${material.label} · ${who}`}>
      {material.kind === "code" ? (
        <CodeView value={material.content ?? ""} label={material.label} fontSize={15} />
      ) : (
        <a href={material.url ?? "#"} target="_blank" className="underline">
          {material.url}
        </a>
      )}
    </Block>
  );
}

function ScoreRow({
  criterion,
  levels,
  level,
  evidence,
  onLevel,
  onEvidence,
}: {
  criterion: Criterion;
  levels: { value: number; label: string }[];
  level: number | null;
  evidence: string;
  onLevel: (level: number) => void;
  onEvidence: (text: string) => void;
}) {
  return (
    <div className="min-w-[28rem] flex-1">
      <p className="font-serif text-lg">{criterion.title}</p>
      <div className="mt-2 grid grid-cols-3 gap-2">
        {levels.map((l) => {
          const picked = level === l.value;
          return (
            <button
              type="button"
              key={l.value}
              onClick={() => onLevel(l.value)}
              aria-pressed={picked}
              aria-label={`${criterion.title}: ${l.label}`}
              className={`flex min-h-11 flex-col items-center rounded-t-full border px-2 pt-3 pb-2 text-center ${
                picked ? "border-ink bg-ink text-paper" : "border-rule"
              }`}
            >
              <span className="font-serif text-2xl">{roman(l.value)}</span>
              <span className={`font-plex text-xs ${picked ? "font-bold" : ""}`}>{l.label}</span>
              <span className="mt-1 text-xs leading-snug">
                <Inline text={criterion.anchors[String(l.value)] ?? ""} />
              </span>
            </button>
          );
        })}
      </div>
      <textarea
        aria-label={`${criterion.title} evidence`}
        value={evidence}
        onChange={(e) => onEvidence(e.target.value)}
        placeholder="Evidence: what did they say or do?"
        rows={2}
        className="mt-2 block w-full resize-none border border-ink/40 bg-transparent px-2 py-1"
      />
    </div>
  );
}

function FlagList({
  flags,
  raised,
  notes,
  toggle,
  onNote,
}: {
  flags: RedFlag[];
  raised: Record<string, unknown>;
  notes: Record<string, string>;
  toggle: (flag: RedFlag) => void;
  onNote: (flag: RedFlag, note: string) => void;
}) {
  if (flags.length === 0) return null;
  return (
    <div className="max-w-xs">
      <p className="font-plex text-xs uppercase tracking-widest">Red flags</p>
      <div className="mt-2 flex flex-col gap-2">
        {flags.map((f) => {
          const on = f.id in raised;
          return (
            <div key={f.id}>
              <button
                type="button"
                onClick={() => toggle(f)}
                aria-pressed={on}
                className={`min-h-11 w-full border px-3 text-left text-sm ${
                  on ? "border-clay bg-clay font-bold text-paper" : "border-clay text-clay"
                }`}
              >
                {on ? "⚑ " : ""}
                {f.text}
              </button>
              {on && (
                <input
                  aria-label={`Note on ${f.text}`}
                  value={notes[f.id] ?? ""}
                  onChange={(e) => onNote(f, e.target.value)}
                  placeholder="Note (optional)"
                  className="mt-1 min-h-9 w-full border border-clay/50 bg-transparent px-2 text-sm"
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// Shows an interviewer script, with the blanks left to fill aloud, like
// [name], set in clay.
function Script({ text }: { text: string }) {
  return text.split(/(\[[^\]]+\])/).map((part, i) =>
    /^\[[^\]]+\]$/.test(part) ? (
      <span key={i} className="font-plex text-base text-clay">
        {part}
      </span>
    ) : (
      <Inline key={i} text={part} />
    ),
  );
}

// "a, b and c".
function listWords(words: string[]): string {
  return words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
}
