// Client side of live sync (spec 03): combine drawing updates, and remember
// what the server has not saved yet so it can be resent after a reconnect.

type Versioned = { id: string; version: number };

/** Combines changed elements and sends at most one update per interval. */
export class Batcher<T extends Versioned> {
  private pending = new Map<string, T>();
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor(private send: (elements: T[]) => void, private interval = 50) {}

  add(elements: readonly T[]) {
    for (const e of elements) this.pending.set(e.id, e);
    // A trailing send always carries the final state of a stroke.
    this.timer ??= setTimeout(() => this.flush(), this.interval);
  }

  flush() {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (!this.pending.size) return;
    const elements = [...this.pending.values()];
    this.pending.clear();
    this.send(elements);
  }
}

/**
 * Tracks this client's updates by their number on the current socket. The
 * server acknowledges each as applied, then reports them saved after commit.
 */
export class Ledger<T> {
  private entries: { n: number; data: T }[] = [];
  private count = 0;
  private lastAck = 0;
  private applied: T[] = [];

  sent(data: T) {
    this.entries.push({ n: ++this.count, data });
  }

  acked(n: number) {
    this.lastAck = n;
    for (const entry of this.entries) {
      if (entry.n <= n && !this.applied.includes(entry.data)) this.applied.push(entry.data);
    }
  }

  saved(n: number) {
    const done = this.entries.filter(e => e.n <= n);
    this.entries = this.entries.filter(e => e.n > n);
    // Keep the saved state as confirmed, drop older confirmations.
    if (done.length) this.applied = [done.at(-1)!.data];
  }

  /** Unsaved updates move to the new socket, numbered from its first send. */
  reconnected() {
    this.count = this.lastAck = 0;
    this.entries = this.entries.map(e => ({ ...e, n: 0 }));
  }

  /** Sent on this socket but not yet applied by the server. */
  unacked(): number {
    return this.count - this.lastAck;
  }

  unsaved(): T[] {
    return this.entries.map(e => e.data);
  }

  confirmed(): T[] {
    return this.applied;
  }

  clear() {
    this.lastAck = this.count;
    this.entries = [];
    this.applied = [];
  }
}

/** The newest version of each element across unsaved board updates. */
export function latestElements<T extends Versioned>(updates: { elements: T[] }[]): T[] {
  const latest = new Map<string, T>();
  for (const { elements } of updates) {
    for (const e of elements) {
      const old = latest.get(e.id);
      if (!old || e.version >= old.version) latest.set(e.id, e);
    }
  }
  return [...latest.values()];
}

/**
 * The code text to resend after joining, or null. Resend only when the server
 * holds text this client had confirmed as applied or saved, so a reset or
 * someone else's newer text is never overwritten.
 */
export function textToResend(server: string, ledger: Ledger<{ text: string }>): string | null {
  const latest = ledger.unsaved().at(-1)?.text;
  if (latest === undefined || latest === server) return null;
  return ledger.confirmed().some(c => c.text === server) ? latest : null;
}
