import { StartInterview } from "./start-interview";

// The account check decides whether this page can render.
export const instant = false;

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-2xl px-6 py-16">
      <p className="font-plex text-xs uppercase tracking-widest">Generate Data</p>
      <h1 className="font-serif text-5xl">Minos</h1>
      <hr className="my-6 border-rule" />
      <StartInterview />
    </main>
  );
}
