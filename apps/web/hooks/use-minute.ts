"use client";

// The current minute in the browser, for text that depends on the time ("2 h ago"). The server render
// has no clock: it gets null, and so does the first browser render, so the two renders agree
// (useSyncExternalStore). One timer serves all components, and a component renders again only when the
// minute changes.
import { useSyncExternalStore } from "react";

const TICK_MS = 15_000;
const listeners = new Set<() => void>();
let timer: number | undefined;

function subscribe(onTick: () => void) {
  listeners.add(onTick);
  timer ??= window.setInterval(() => {
    for (const listener of listeners) listener();
  }, TICK_MS);
  return () => {
    listeners.delete(onTick);
    if (listeners.size === 0 && timer !== undefined) {
      window.clearInterval(timer);
      timer = undefined;
    }
  };
}

function currentMinute(): number {
  return Math.floor(Date.now() / 60_000);
}

/** Minutes since 1970 in the browser. Null on the server and during hydration. */
export function useMinute(): number | null {
  return useSyncExternalStore(subscribe, currentMinute, () => null);
}
