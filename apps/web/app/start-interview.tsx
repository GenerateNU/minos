"use client";

import { useEffect, useState } from "react";

import { api, type Cycle, type TemplateSummary } from "@/lib/api";

import { useChief } from "./access";

const NEW_CYCLE = "__new";

// Starts a session: candidate, cycle, template and length. Lists only the
// latest version of each template.
export function StartInterview() {
  const chief = useChief();
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [cycles, setCycles] = useState<Cycle[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [cycleId, setCycleId] = useState("");
  const [newCycle, setNewCycle] = useState("");
  const [templateKey, setTemplateKey] = useState("");
  const [formats, setFormats] = useState<string[]>([]);
  const [format, setFormat] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([api.templates(), api.cycles()]).then(([all, cyc]) => {
      const latest = all.filter((t) => !all.some((o) => o.id === t.id && o.version > t.version));
      setTemplates(latest);
      setCycles(cyc);
      if (latest[0]) setTemplateKey(`${latest[0].id}@${latest[0].version}`);
      setCycleId(cyc.at(-1)?.id ?? (chief ? NEW_CYCLE : ""));
    }, (e: Error) => setError(e.message));
  }, [chief]);

  useEffect(() => {
    if (!templateKey) return;
    const [id, version] = templateKey.split("@");
    api.template(id, Number(version)).then((t) => {
      const names = Object.keys(t.formats);
      setFormats(names);
      setFormat(names[0] ?? "");
    }, (e: Error) => setError(e.message));
  }, [templateKey]);

  async function start(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const cycle = cycleId === NEW_CYCLE ? (await api.createCycle(newCycle)).id : cycleId;
      const [template_id, version] = templateKey.split("@");
      const session = await api.createSession({
        cycle_id: cycle,
        template_id,
        template_version: Number(version),
        format,
        candidate_name: name,
        candidate_email: email.trim() || null,
      });
      // A full navigation, so the home page needs no router (and its test none).
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign(`/s/${session.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const field = "mt-1 block min-h-11 w-full border border-ink/40 bg-transparent px-3";
  return (
    <form onSubmit={start} className="space-y-5">
      <label className="block">
        <span className="font-plex text-xs uppercase tracking-widest">Candidate name</span>
        <input required value={name} onChange={(e) => setName(e.target.value)} className={field} />
      </label>
      <label className="block">
        <span className="font-plex text-xs uppercase tracking-widest">Email (optional)</span>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className={field} />
      </label>
      <label className="block">
        <span className="font-plex text-xs uppercase tracking-widest">Cycle</span>
        <select aria-label="Cycle" value={cycleId} onChange={(e) => setCycleId(e.target.value)} className={field}>
          {cycles.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
          {chief && <option value={NEW_CYCLE}>New cycle…</option>}
          {!chief && !cycles.length && <option value="">Ask a Chief to create a cycle</option>}
        </select>
      </label>
      {cycleId === NEW_CYCLE && (
        <label className="block">
          <span className="font-plex text-xs uppercase tracking-widest">New cycle name</span>
          <input
            required
            value={newCycle}
            onChange={(e) => setNewCycle(e.target.value)}
            placeholder="Spring 2027"
            className={field}
          />
        </label>
      )}
      <div className="grid grid-cols-[1fr_10rem] gap-4">
        <label className="block">
          <span className="font-plex text-xs uppercase tracking-widest">Template</span>
          <select aria-label="Template" value={templateKey} onChange={(e) => setTemplateKey(e.target.value)} className={field}>
            {templates.map((t) => (
              <option key={`${t.id}@${t.version}`} value={`${t.id}@${t.version}`}>
                {t.name} v{t.version}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="font-plex text-xs uppercase tracking-widest">Length</span>
          <select aria-label="Length" value={format} onChange={(e) => setFormat(e.target.value)} className={field}>
            {formats.map((f) => (
              <option key={f} value={f}>
                {f} min
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p className="text-clay">{error}</p>}
      <button
        type="submit"
        disabled={busy || !cycleId || !templateKey || !format}
        className="min-h-11 bg-clay px-5 font-plex text-sm text-paper disabled:opacity-40"
      >
        Start interview
      </button>
    </form>
  );
}
