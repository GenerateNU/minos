import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { Batcher, Ledger, latestElements, textToResend } from "./live-sync";

type El = { id: string; version: number };

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

// 16: drawing is combined to at most 20 updates a second, final state included.

test("a stroke sends at most one update per 50 ms, always ending on its final state", () => {
  const sent: El[][] = [];
  const batch = new Batcher<El>(elements => sent.push(elements), 50);
  for (let version = 1; version <= 60; version++) {
    batch.add([{ id: "stroke", version }]);
    vi.advanceTimersByTime(1000 / 60);
  }
  vi.advanceTimersByTime(50);
  expect(sent.length).toBeLessThanOrEqual(21);
  expect(sent.length).toBeGreaterThanOrEqual(15);
  expect(sent.at(-1)).toEqual([{ id: "stroke", version: 60 }]);
});

test("each update carries the latest version of every element changed since the last", () => {
  const sent: El[][] = [];
  const batch = new Batcher<El>(elements => sent.push(elements), 50);
  batch.add([{ id: "a", version: 1 }]);
  batch.add([{ id: "b", version: 1 }, { id: "a", version: 2 }]);
  vi.advanceTimersByTime(50);
  expect(sent).toEqual([[{ id: "a", version: 2 }, { id: "b", version: 1 }]]);
});

test("ending a stroke sends at once", () => {
  const sent: El[][] = [];
  const batch = new Batcher<El>(elements => sent.push(elements), 50);
  batch.add([{ id: "a", version: 7 }]);
  batch.flush();
  expect(sent).toEqual([[{ id: "a", version: 7 }]]);
  vi.advanceTimersByTime(100);
  expect(sent).toHaveLength(1);
});

// Resending after a reconnect.

test("unsaved board elements are resent at their latest version", () => {
  const ledger = new Ledger<{ elements: El[] }>();
  ledger.sent({ elements: [{ id: "a", version: 1 }] });
  ledger.sent({ elements: [{ id: "a", version: 2 }, { id: "b", version: 1 }] });
  ledger.sent({ elements: [{ id: "c", version: 1 }] });
  ledger.saved(1);
  expect(latestElements(ledger.unsaved())).toEqual([
    { id: "a", version: 2 }, { id: "b", version: 1 }, { id: "c", version: 1 },
  ]);
  ledger.saved(3);
  expect(ledger.unsaved()).toEqual([]);
});

test("a new socket keeps unsaved edits but starts counting again", () => {
  const ledger = new Ledger<{ text: string }>();
  ledger.sent({ text: "a" });
  ledger.sent({ text: "ab" });
  ledger.reconnected();
  ledger.sent({ text: "abc" });
  ledger.saved(1);
  expect(ledger.unsaved()).toEqual([]);
});

// 28: typing during a brief disconnect is kept, a reset or newer text is not overwritten.

test("code is resent when the server holds text this client had applied", () => {
  const ledger = new Ledger<{ text: string }>();
  ledger.sent({ text: "SELECT" });
  ledger.acked(1);
  ledger.sent({ text: "SELECT *" });
  expect(textToResend("SELECT", ledger)).toBe("SELECT *");
});

test("code is resent when the server only has text this client saw saved", () => {
  const ledger = new Ledger<{ text: string }>();
  ledger.sent({ text: "SELECT" });
  ledger.acked(1);
  ledger.saved(1);
  ledger.sent({ text: "SELECT *" });
  ledger.reconnected();
  expect(textToResend("SELECT", ledger)).toBe("SELECT *");
});

test("code is not resent over a reset or someone else's newer text", () => {
  const ledger = new Ledger<{ text: string }>();
  ledger.sent({ text: "mine" });
  ledger.acked(1);
  ledger.sent({ text: "mine too" });
  expect(textToResend("plot,owner\n", ledger)).toBeNull();
  expect(textToResend("theirs", ledger)).toBeNull();
});

test("nothing is resent when the server already has the latest text", () => {
  const ledger = new Ledger<{ text: string }>();
  ledger.sent({ text: "done" });
  expect(textToResend("done", ledger)).toBeNull();
});
