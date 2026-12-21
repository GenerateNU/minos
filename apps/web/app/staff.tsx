"use client";

import { useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { post } from "./access";

type Staff = components["schemas"]["Staff"];
type Person = components["schemas"]["Person"];
type Link = components["schemas"]["Link"];
const action = "min-h-11 text-sm underline underline-offset-4";
const field = "min-h-12 border border-rule bg-transparent px-4";
const label = "block mb-2 font-plex text-xs uppercase tracking-widest";

export function StaffPanel({ user }: { user: Person }) {
  const [staff, setStaff] = useState<Staff>();
  const [link, setLink] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    let live = true;
    post<Staff>("staff").then(
      data => { if (live) setStaff(data); },
      () => { if (live) setNotice("Could not load staff."); },
    );
    return () => { live = false; };
  }, []);

  useEffect(() => {
    const deadlines = staff?.pending.map(entry => Date.parse(entry.expires)) ?? [];
    const next = Math.min(...deadlines.filter(time => time > now));
    if (!Number.isFinite(next)) return;
    const timer = window.setTimeout(() => setNow(Date.now()), next - Date.now());
    return () => window.clearTimeout(timer);
  }, [staff, now]);

  async function perform(path: string, body: object, form?: HTMLFormElement) {
    setBusy(true);
    setLink("");
    setNotice("");
    try {
      const result = await post<Link | null>(path, body);
      if (result) setLink(result.url);
      form?.reset();
      setStaff(await post<Staff>("staff"));
    } catch (error) {
      setNotice(error instanceof ApiError ? error.detail : (error as Error).message);
      if (path === "revoke" && error instanceof ApiError && error.status === 409) {
        try {
          setStaff(await post<Staff>("staff"));
        } catch {
          setNotice(error.detail + " Reload to refresh the staff list.");
        }
      }
    } finally {
      setBusy(false);
    }
  }

  return <fieldset disabled={busy || !staff}>
    <h3 className="font-serif text-3xl">Email allowlist</h3>
    <p className="mt-2">Staff have 14 days to sign in with their approved Google account. You can re-add an expired email.</p>
    <form className="my-6 flex flex-wrap items-end gap-4" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      void perform("allowlist", {email: data.get("email"), role: data.get("role")}, form);
    }}>
      <label className="grow">
        <span className={label}>Google email</span>
        <input type="email" name="email" className={field + " w-full"} required />
      </label>
      <label>
        <span className={label}>Role</span>
        <select name="role" aria-describedby="role-help" className={field}><option>Interviewer</option><option>Chief</option></select>
      </label>
      <button className="min-h-12 bg-clay px-5 text-paper">Add to allowlist</button>
      <p id="role-help" className="basis-full text-sm">
        Interviewers run and review their own interviews. Chiefs can also review all interviews and manage staff and cycles.
      </p>
    </form>
    {notice && <p role="alert" className="text-clay">{notice}</p>}
    {staff?.pending.map(({email, role, expires}) => {
      const deadline = new Date(expires);
      const expired = deadline.getTime() <= now;
      return <div key={email} className="flex flex-wrap items-center gap-4 border-t border-rule py-2">
        <div className="mr-auto">
          <span>{email}</span> &middot; {role}
          <time dateTime={expires} className="block text-sm">
            {expired ? "Expired" : "Expires"} {deadline.toLocaleString()}
          </time>
        </div>
        {expired && <button className={action} onClick={() => perform("allowlist", {email, role})}>Re-add</button>}
        <button className={action} onClick={() => perform("revoke", {email})}>Remove</button>
      </div>;
    })}
    <h3 className="mt-12 mb-4 font-serif text-3xl">Active accounts</h3>
    {link && <label className="mb-6 block">
      Share privately after verifying the recipient. This link works once for 10 minutes.
      <input aria-label="Private link" readOnly value={link} onFocus={e => e.target.select()} className={field + " mt-2 w-full"} />
    </label>}
    {staff?.people.map(({email, id, role}) =>
      <div key={id} className="flex flex-wrap items-center gap-x-5 border-t border-rule py-3">
        <span className="mr-auto">{email} &middot; {role}</span>
        {id !== user.id && <>
          {role === "Interviewer" ? <>
            <button aria-label={"Sign-in link for " + email} className={action} onClick={() => perform("fallback", {id})}>Sign-in link</button>
            <button className={action} onClick={() => perform("revoke-link", {email})}>Revoke link</button>
          </> : <button className={action} onClick={() => confirm("Demote " + email + " to Interviewer?") && perform("demote", {id})}>Demote</button>}
          <button className={action + " text-clay"} onClick={() => confirm("Disable " + email + "?") && perform("disable", {id})}>Disable</button>
        </>}
      </div>
    )}
  </fieldset>;
}
