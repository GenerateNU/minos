"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useSelectedLayoutSegment } from "next/navigation";
import NextLink from "next/link";
import { Brand } from "@/components/brand";
import { call } from "@/lib/api";
import type { components } from "@/lib/api-types";

type Person = components["schemas"]["Person"];

type Link = components["schemas"]["Link"];
const Account = createContext<Person | null>(null);
export const useAccount = () => useContext(Account);
export const useChief = () => useAccount()?.role === "Chief";
const button = "min-h-11 bg-clay px-5 text-sm text-paper disabled:opacity-50";
const action = "min-h-11 underline underline-offset-4 text-sm";

export const post = <T,>(path: string, data?: object) => call<T>("POST", "/auth/" + path, data);

export function Access({ children }: { children: ReactNode }) {
  const segment = useSelectedLayoutSegment();
  if (segment === "c" || segment === "preview") return children;
  return <StaffAccess>{children}</StaffAccess>;
}

function StaffAccess({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Person | null>();
  const [error, setError] = useState("");
  const [login, setLogin] = useState("");

  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    function readLink() {
      const params = new URLSearchParams(location.hash.slice(1));
      if (params.has("login")) {
        setLogin(params.get("login") ?? "");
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
      Promise.resolve().then(() => setError("Sign-in failed. Choose your approved Google account or ask a Chief to check your email on the allowlist."));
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
      if (user || login) {
        if (user) await post("logout");
        else await post("redeem", { token: login });
        location.replace("/");
      } else {
        const result = await post<Link>("google");
        location.assign(result.url);
      }
    } catch {
      setBusy(false);
      setError(login ? "Request a new link from a Chief." : "Unable to connect. Please try again.");
    }
  }

  if (!user) return (
    <main className="mx-auto my-auto w-full max-w-lg px-8 py-24">
      <p className="font-plex text-xs uppercase tracking-widest">Generate Data / Staff</p>
      <h1 className="mt-5 border-b border-rule pb-5 text-7xl"><Brand /></h1>
      {user === null && <>
        <p className="my-6 text-lg">{login ? "Use your one-time sign-in link." : "Sign in to run an interview or review a scorecard."}</p>
        <button className={button} disabled={busy} onClick={enter}>
          {login ? "Continue" : "Sign in with Google"}
        </button>
      </>}
      {error && <p role="alert" className="mt-5 text-clay">{error}</p>}
    </main>
  );

  return <Account.Provider value={user}>
    <header className="flex flex-wrap items-center gap-x-5 border-b border-rule px-6 md:px-[6vw] py-2 text-sm">
      <NextLink className="mr-auto text-3xl" href="/"><Brand /></NextLink>
      <span>{user.email}</span><span className="font-plex text-xs uppercase">{user.role}</span>
      <button className={action} disabled={busy} onClick={enter}>Sign out</button>
    </header>
    {error && <p role="alert" className="text-clay">{error}</p>}
    {children}
  </Account.Provider>;
}
