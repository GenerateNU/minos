// API client. Types come from lib/api-types.ts, generated from the API's
// OpenAPI schema (`pnpm gen:api`); never edit that file by hand.

import type { components } from "./api-types";

type Schemas = components["schemas"];
export type Cycle = Schemas["Cycle"];
export type TemplateSummary = Schemas["TemplateSummary"];
export type Template = Schemas["Template"];
export type Criterion = Schemas["Criterion"];
export type Material = Schemas["Material"];
export type RedFlag = Schemas["RedFlag"];
export type SavedRoom = Schemas["SavedRoom"];
export type InterviewSession = Schemas["InterviewSession"];
export type CandidateView = Schemas["CandidateView"];
type NewSession = Schemas["NewSession"];
type Decision = Schemas["DecisionIn"];

const API = "/api";

export class ApiError extends Error {
  constructor(readonly status: number, readonly detail: string, operation: string) {
    super(`${operation} failed: ${detail}`);
  }
}

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401 && path !== "/auth/me") window.location.replace("/");
  if (!response.ok) {
    if (response.status === 401 && path === "/auth/me") return null as T;
    const { detail } = (await response.json().catch(() => ({}))) as { detail?: unknown };
    const reason = typeof detail === "string" ? detail : `${response.status}`;
    throw new ApiError(response.status, reason, `${method} ${path}`);
  }
  return (await response.json()) as T;
}

const s = (id: string) => `/sessions/${id}`;

export const api = {
  cycles: () => call<Cycle[]>("GET", "/cycles"),
  createCycle: (name: string) => call<Cycle>("POST", "/cycles", { name }),
  templates: () => call<TemplateSummary[]>("GET", "/templates"),
  template: (id: string, version: number) =>
    call<Template>("GET", `/templates/${id}/${version}`),
  createSession: (body: NewSession) => call<InterviewSession>("POST", "/sessions", body),
  savedWork: (id: string) => call<SavedRoom[]>("GET", `${s(id)}/work`),
  session: (id: string) => call<InterviewSession>("GET", s(id)),
  setCurrent: (id: string, section_id: string | null) =>
    call<InterviewSession>("PUT", `${s(id)}/current`, { section_id }),
  setScore: (id: string, criterion: string, level: number | null, evidence: string) =>
    call<InterviewSession>("PUT", `${s(id)}/scores/${criterion}`, { level, evidence }),
  setRedFlag: (id: string, flag: string, raised: boolean, note: string) =>
    call<InterviewSession>("PUT", `${s(id)}/red-flags/${flag}`, { raised, note }),
  setNotes: (id: string, section: string, text: string) =>
    call<InterviewSession>("PUT", `${s(id)}/notes/${section}`, { text }),
  setHint: (id: string, section: string, index: number, used: boolean) =>
    call<InterviewSession>("PUT", `${s(id)}/hints/${section}/${index}`, { used }),
  setStrengths: (id: string, text: string) =>
    call<InterviewSession>("PUT", `${s(id)}/strengths`, { text }),
  setRecording: (id: string, url: string | null) =>
    call<InterviewSession>("PUT", `${s(id)}/recording`, { url }),
  submit: (id: string) => call<InterviewSession>("POST", `${s(id)}/submit`),
  unlock: (id: string) => call<InterviewSession>("POST", `${s(id)}/unlock`),
  setDecision: (id: string, body: Decision) =>
    call<InterviewSession>("PUT", `${s(id)}/decision`, body),
  candidate: (id: string) => call<CandidateView>("GET", `${s(id)}/candidate`),
};

const NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];

export function roman(n: number): string {
  return NUMERALS[n - 1] ?? String(n);
}

export function clock(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const sec = seconds % 60;
  return `${m}:${String(sec).padStart(2, "0")}`;
}
