"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useSelectedLayoutSegment } from "next/navigation";
import NextLink from "next/link";
import { call } from "@/lib/api";
import type { components } from "@/lib/api-types";

type Person = components["schemas"]["Person"];
type Staff = components["schemas"]["Staff"];
type Link = components["schemas"]["Link"];
const Chief = createContext(false);
export const useChief = () => useContext(Chief);
const button = "min-h-11 bg-clay px-5 text-sm text-paper disabled:opacity-50";
const action = "min-h-11 underline underline-offset-4 text-sm";
const field = "min-h-11 border border-rule bg-transparent px-3";
const post = <T,>(path: string, data?: object) => call<T>("POST", "/auth/" + path, data);

export function Access({ children }: { children: ReactNode }) {
  const segment = useSelectedLayoutSegment();
  const [user, setUser] = useState<Person | null>();
  const [error, setError] = useState("");
  const [link, setLink] = useState({ invite: "", login: "" });
  const [manage, setManage] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    function readLink() {
      const params = new URLSearchParams(location.hash.slice(1));
      if (params.has("invite") || params.has("login")) {
        setLink({ invite: params.get("invite") ?? "", login: params.get("login") ?? "" });
        history.replaceState(history.state, "", location.pathname);
        setUser(null);
        return true;
      }
      return false;
    }
    async function refresh() {
      try {
        const me = await call<Person | null>("GET", "/auth/me");
        if (active) setUser(me);
      } catch {
        if (active) setError("Unable to check your account. Reload to try again.");
      }
    }
    if (!readLink()) void refresh();
    if (location.search.includes("signin=failed")) {
      Promise.resolve().then(() => setError("Sign-in failed. Reopen your invite and choose the invited Google account, or try signing in again."));
    }
    function restore(event: PageTransitionEvent) {
      if (event.persisted) location.reload();
    }
    window.addEventListener("pageshow", restore);
    window.addEventListener("hashchange", readLink);
    return () => {
      active = false;
      window.removeEventListener("pageshow", restore);
      window.removeEventListener("hashchange", readLink);
    };
  }, []);

  useEffect(() => {
    if (!user) return;
    const timer = setInterval(async () => {
      try {
        const next = await call<Person | null>("GET", "/auth/me");
        if (next?.id !== user.id || next?.role !== user.role) location.replace("/");
      } catch {
        setError("Connection lost. Check your network and reload.");
      }
    }, 60000);
    return () => clearInterval(timer);
  }, [user]);

  async function enter() {
    setBusy(true);
    try {
      if (user || link.login) {
        if (user) await post("logout");
        else await post("redeem", { token: link.login });
        location.replace("/");
      } else {
        const result = await post<Link>("google", { token: link.invite });
        location.assign(result.url);
      }
    } catch {
      setBusy(false);
      setError(link.login ? "Request a new link from a Chief." : "Unable to connect. Please try again.");
    }
  }

  if (!user) return (
    <main className="mx-auto my-auto w-full max-w-lg px-8 py-24">
      <p className="font-plex text-xs uppercase tracking-widest">Generate Data / Staff</p>
      <h1 className="mt-5 border-b border-rule pb-5 font-serif text-7xl">Minos</h1>
      {user === null && <>
        <p className="my-6 text-lg">{link.login ? "Use your one-time sign-in link." : link.invite ? "Choose the Google account that received this invite." : "Sign in to run an interview or review a scorecard."}</p>
        <button className={button} disabled={busy} onClick={enter}>
          {link.login ? "Continue" : link.invite ? "Continue with Google" : "Sign in with Google"}
        </button>
      </>}
      {error && <p role="alert" className="mt-5 text-clay">{error}</p>}
    </main>
  );
  // The candidate preview may be screen-shared. Keep staff details out.
  if (segment === "c") return children;
  const chief = user.role === "Chief";
  return <Chief.Provider value={chief}>
    <header className="flex flex-wrap items-center gap-x-5 border-b border-rule px-6 text-sm">
      <NextLink className="mr-auto font-serif text-2xl" href="/">Minos</NextLink>
      <span>{user.email}</span><span className="font-plex text-xs uppercase">{user.role}</span>
      {chief && <button className={action} onClick={() => setManage(!manage)}>{manage ? "Close staff" : "Manage staff"}</button>}
      <button className={action} disabled={busy} onClick={enter}>Sign out</button>
    </header>
    {error && <p role="alert" className="text-clay">{error}</p>}
    {chief && manage && <StaffPanel user={user} />}
    {children}
  </Chief.Provider>;
}

function StaffPanel({ user }: { user: Person }) {
  const [staff, setStaff] = useState<Staff>();
  const [url, setUrl] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    post<Staff>("staff").then(setStaff, () => setNotice("Could not load staff."));
  }, []);

  async function perform(path: string, body: object) {
    setBusy(true);
    setUrl("");
    setNotice("");
    try {
      const result = await post<Link | null>(path, body);
      if (result) setUrl(result.url);
      else setNotice("Staff access updated.");
      setStaff(await post<Staff>("staff"));
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <fieldset disabled={busy} className="border-b border-rule px-6 py-8">
    <div className="mx-auto max-w-3xl">
      <h2 className="font-serif text-4xl">Staff access</h2>
      <form className="my-5 flex flex-wrap gap-3" onSubmit={event => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        void perform("invite", {email:data.get("email"),role:data.get("role")});
      }}>
        <input type="email" name="email" aria-label="Invite email" placeholder="Google account email" className={field + " grow"} required />
        <select name="role" aria-label="Invite role" className={field}><option>Interviewer</option><option>Chief</option></select>
        <button className={button}>Create invite</button>
      </form>
      {url && <label className="mb-5 block">Private link &middot; Copy now and share privately. Expires in {url.includes("#login=") ? "10 minutes" : "48 hours"}.
        <input aria-label="Private link" readOnly value={url} onFocus={e => e.target.select()} className={field + " mt-2 w-full"} />
      </label>}
      {notice && <p role="status">{notice}</p>}
      {staff?.pending.map(email => <div key={email} className="flex items-center justify-between border-t border-rule">
        Pending &middot; {email}<button className={action} onClick={() => perform("revoke", {email})}>Revoke invite</button>
      </div>)}
      {staff?.people.map(({email,id,role}) => <div key={id} className="flex flex-wrap items-center gap-x-4 border-t border-rule py-2">
        <span className="mr-auto">{email} &middot; {role}</span>
        {id !== user.id && <>
          {role === "Interviewer" ? <>
            <button aria-label={"Sign-in link for " + email} className={action} onClick={() => perform("fallback",{id})}>Sign-in link</button>
            <button className={action} onClick={() => perform("revoke",{email})}>Revoke link</button>
          </> : <button className={action} onClick={() => confirm("Demote " + email + " to Interviewer?") && perform("demote",{id})}>Demote</button>}
          <button className={action} onClick={() => confirm("Disable " + email + "?") && perform("disable",{id})}>Disable</button>
        </>}
      </div>)}
    </div>
  </fieldset>;
}
