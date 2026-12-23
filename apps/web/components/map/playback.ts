"use client";

// The clock of a simulation on the live map (`map-scenario-v4`). A simulation is a playback: one time
// value in ms, and every mark of the map and every number of the panel is a function of that value. So a
// person can pause, go back and drag the playhead, and the map always shows the state of that time.
// The clock is an external store (useSyncExternalStore): the time changes on each frame, and a component
// reads only the value that it needs (`usePlayback` with a selector), so the map does not render again
// on each frame.
import { useSyncExternalStore } from "react";

/** The most time in ms that one frame can add: a tab in the background gives no frames. */
const MAX_FRAME_MS = 100;

export class PlaybackClock {
  private time = 0;
  private length = 0;
  private running = false;
  private rate = 1;
  private frame = 0;
  private last = 0;
  private readonly listeners = new Set<() => void>();

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  /** The time of the playhead in ms. */
  get t(): number {
    return this.time;
  }

  get duration(): number {
    return this.length;
  }

  get playing(): boolean {
    return this.running;
  }

  get speed(): number {
    return this.rate;
  }

  /** True: the playhead is at the end. */
  get ended(): boolean {
    return this.length > 0 && this.time >= this.length;
  }

  private emit() {
    for (const listener of this.listeners) listener();
  }

  private tick = (now: number) => {
    if (!this.running) return;
    const step = Math.min(MAX_FRAME_MS, now - this.last) * this.rate;
    this.last = now;
    this.time = Math.min(this.length, this.time + step);
    if (this.time >= this.length) this.running = false;
    this.emit();
    if (this.running) this.frame = requestAnimationFrame(this.tick);
  };

  /**
   * Sets the length of the playback. The playhead stays, or moves back to the new end. A playhead at
   * the end stays at the end: a chapter that comes late (the market model) does not move it back.
   */
  setDuration(ms: number) {
    if (ms === this.length) return;
    const atEnd = this.length > 0 && this.time >= this.length;
    this.length = ms;
    if (atEnd || this.time > ms) this.time = ms;
    this.emit();
  }

  play() {
    if (this.running || this.length <= 0) return;
    if (this.time >= this.length) this.time = 0;
    this.running = true;
    this.last = performance.now();
    this.frame = requestAnimationFrame(this.tick);
    this.emit();
  }

  pause() {
    if (!this.running) return;
    this.running = false;
    cancelAnimationFrame(this.frame);
    this.emit();
  }

  toggle() {
    if (this.running) this.pause();
    else this.play();
  }

  /** Moves the playhead. It keeps playing if it played. */
  seek(ms: number) {
    this.time = Math.max(0, Math.min(this.length, ms));
    this.last = performance.now();
    this.emit();
  }

  setSpeed(rate: number) {
    this.rate = rate;
    this.emit();
  }

  /** Back to the start, stopped. */
  reset() {
    this.running = false;
    cancelAnimationFrame(this.frame);
    this.time = 0;
    this.emit();
  }
}

/**
 * A value of the clock. The component renders again only when the value changes, so the selector must
 * give a number, a string or a boolean (for example the index of the chapter, or a progress in steps).
 */
export function usePlayback<T extends number | string | boolean | null>(
  clock: PlaybackClock,
  select: (clock: PlaybackClock) => T,
): T {
  return useSyncExternalStore(
    clock.subscribe,
    () => select(clock),
    () => select(clock),
  );
}

/** A value from 0 to 1 in `steps` steps: enough for a smooth change, with few renders. */
export function inSteps(value: number, steps: number): number {
  return Math.round(Math.max(0, Math.min(1, value)) * steps) / steps;
}

/** Slow at the two ends (cubic). For a value that moves from one state to another on screen. */
export function easeInOut(x: number): number {
  const v = Math.max(0, Math.min(1, x));
  return v < 0.5 ? 4 * v * v * v : 1 - (-2 * v + 2) ** 3 / 2;
}

/** Fast at the start, slow at the end. For a mark that comes in. */
export function easeOut(x: number): number {
  const v = Math.max(0, Math.min(1, x));
  return 1 - (1 - v) ** 3;
}
