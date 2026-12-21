"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Plus } from "lucide-react";
import { api, call, type Cycle } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { useAccount } from "./access";
import { StartInterview } from "./start-interview";
import { StaffPanel } from "./staff";

type Summary = components["schemas"]["SessionSummary"];
type Tab = "Sessions" | "Cycles" | "Staff" | "Start";
const primary = "inline-flex items-center justify-center gap-2 bg-clay px-5 min-h-12 text-paper disabled:opacity-40";
const label = "font-plex uppercase tracking-widest text-xs";
const cell = "py-5 pr-6 text-left";

export function Home() {
  const user = useAccount();
  const chief = user?.role === "Chief";
  const [tab, setTab] = useState<Tab>("Sessions");
  const [cycles, setCycles] = useState<Cycle[]>([]);
  const [sessions, setSessions] = useState<Summary[]>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!user || tab === "Staff") return;
    let live = true;
    Promise.all([api.cycles(), call<Summary[]>("GET", "/sessions")]).then(
      ([list, rows]) => {
        if (live) {
          setCycles(list);
          setSessions(rows);
          setError("");
        }
      },
      (e: Error) => { if (live) setError(e.message); },
    );
    return () => { live = false; };
  }, [user, tab]);

  function open(next: Tab) {
    if (next === tab) return;
    setError("");
    setSessions(undefined);
    setTab(next);
  }

  async function updateCycle(change: Promise<Cycle>, form?: HTMLFormElement) {
    setBusy(true);
    setError("");
    try {
      await change;
      form?.reset();
      setCycles(await api.cycles());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const active = cycles.find(c => c.active);
  const title = tab === "Sessions" ? (chief ? "Interview sessions" : "My interviews")
    : tab === "Start" ? "Start interview" : tab;
  const tabs = ["Sessions", "Cycles", "Staff"] as const;

  return (
    <main className="mx-auto w-full max-w-6xl px-6 py-10 md:py-14">
      <h1 className="sr-only">Minos</h1>
      {chief && (
        <nav aria-label="Workspace" className="mb-10 flex gap-8 border-b border-rule">
          {tabs.map(name => (
            <button key={name} disabled={busy} aria-current={tab === name ? "page" : undefined}
              className="min-h-11 border-b-2 border-transparent px-1 pb-3 aria-[current=page]:border-clay aria-[current=page]:text-clay"
              onClick={() => open(name)}>{name}</button>
          ))}
        </nav>
      )}
      <div className="mb-9 flex flex-wrap items-end justify-between gap-5">
        <div>
          <p className={label + " mb-3 text-olive"}>Generate Data / {user?.role}</p>
          <h2 className="font-serif text-5xl tracking-tight md:text-6xl">{title}</h2>
        </div>
        {tab === "Sessions" &&
          <button className={primary} disabled={!active || !sessions} onClick={() => open("Start")}>
            <Plus size={18} aria-hidden /> Start interview
          </button>}
        {tab === "Start" && <button className="min-h-11 underline" onClick={() => open("Sessions")}>Cancel</button>}
      </div>
      {error && <p className="mb-6 text-clay" role="alert">{error}</p>}
      {tab === "Staff" && chief && user && <StaffPanel user={user} />}
      {!sessions && !error && tab !== "Staff" && <p role="status">Loading...</p>}
      {tab === "Start" && sessions && <div className="max-w-xl"><StartInterview cycles={cycles} /></div>}
      {tab === "Cycles" && chief && sessions && (
        <fieldset disabled={busy}>
          <form className="mb-9 flex flex-wrap gap-3" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            const name = String(new FormData(form).get("name"));
            void updateCycle(api.createCycle(name), form);
          }}>
            <input className="min-h-12 border border-rule px-4" aria-label="Cycle name" name="name" placeholder="Cycle name" required />
            <button className={primary}>Create cycle</button>
          </form>
          <table className="w-full text-left">
            <thead className={label}><tr><th className={cell}>Cycle</th><th className="text-right">Selection</th></tr></thead>
            <tbody>{cycles.map(c => <tr key={c.id} className="border-t border-rule">
              <td className="py-4 font-serif text-2xl">{c.name}</td>
              <td className="text-right">{c.active ? <span className="text-olive">Active</span> :
                <button className="min-h-11 text-clay underline" onClick={() => updateCycle(call<Cycle>("PUT", "/cycles/" + c.id + "/active"))}>Set active</button>}
              </td>
            </tr>)}</tbody>
          </table>
        </fieldset>
      )}
      {tab === "Sessions" && sessions && <Overview chief={chief} rows={sessions} cycles={cycles} />}
    </main>
  );
}

function Overview({chief, rows, cycles}: {chief:boolean; rows:Summary[]; cycles:Cycle[]}) {
  const active = cycles.find(c => c.active);
  if (!active) return <p className="border-t border-rule py-8">{chief
    ? "Create your first cycle in Cycles to start interviewing."
    : "Ask a Chief to create a cycle before starting an interview."}</p>;
  const pending = rows.filter(s => s.needs_decision).length;
  return <>
    <div className="flex flex-wrap items-baseline justify-between gap-3 border-t border-ink py-5">
      <h3 className="font-serif text-3xl">{chief ? active.name : "All cycles"}</h3>
      <p className={label}>{rows.length} {rows.length === 1 ? "session" : "sessions"}
        {chief && <span className="ml-5 text-clay">{pending} awaiting decision</span>}
      </p>
    </div>
    {!rows.length ? <p className="border-t border-rule py-8">No interviews yet.</p> :
      <div className="overflow-x-auto">
        <table className="w-full whitespace-nowrap text-left">
          <thead className={label + " border-y border-rule"}>
            <tr>{["Candidate",chief ? "Interviewer" : "Cycle","Status",chief ? "Decision" : "Next step"].map(t =>
              <th key={t} className="py-4 pr-6 font-normal">{t}</th>)}</tr>
          </thead>
          <tbody>{rows.map(s => {
            const submitted = s.status === "submitted";
            const href = "/s/" + s.id + (submitted ? "/scorecard" : "");
            return <tr key={s.id} className="border-b border-rule hover:bg-ink/[0.03]">
              <td className={cell}><Link className="inline-flex min-h-11 items-center gap-2 font-serif text-2xl hover:underline" href={href}>
                {s.candidate_name}<ArrowUpRight aria-hidden size={16} className="text-clay" />
              </Link></td>
              <td className={cell}>{chief ? s.interviewer_email : cycles.find(c => c.id === s.cycle_id)?.name}</td>
              <td className={cell}><span className={submitted ? "text-olive" : ""}>{submitted ? "Submitted" : "In progress"}</span></td>
              <td className={cell}>{chief
                ? s.needs_decision ? <Link className="text-clay underline" href={href}>Needs decision</Link> : submitted ? "Recorded" : "Pending submission"
                : <Link className="text-clay underline" href={href}>{submitted ? "View scorecard" : "Resume"}</Link>}
              </td>
            </tr>;
          })}</tbody>
        </table>
      </div>}
  </>;
}
