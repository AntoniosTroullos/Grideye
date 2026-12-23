"use client";

// The streamed text of the chat in the scenario chat, shown word by word. The API sends
// the text in bursts (measured on 2026-12-10: 6 to 8 pieces at the same time, then a pause of about
// 300 ms); the reveal runs at a steady pace and goes faster when it falls behind, so the text flows in
// and does not jump. A burst of 80 words takes about 0.5 s. Each new word fades in from a 2 px blur (300 ms, strong
// ease-out). A word that is still incomplete waits for its end, so it never fades in two times.
//
// A text that is complete when it first shows comes at once. With reduced motion the text comes as it
// arrives (no pace) and each word only fades. The effect only paces the reveal: it fetches no data.
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";

/** The pace while the reveal keeps up with the stream, in words per second. */
const BASE_WORDS_PER_S = 40;
/** Each word that waits adds this pace, so a burst of 30 words drains in about 0.2 s. */
const CATCH_UP_PER_S = 5;
/** After the stream of the text ends, the rest comes at least this fast. */
const END_WORDS_PER_S = 120;
/** An incomplete last word shows when the text did not grow for this long (the chat paused). */
const PARTIAL_WAIT_MS = 300;

const WORD =
  "transition-[opacity,filter] duration-300 ease-out-strong starting:opacity-0 starting:blur-[2px] motion-reduce:starting:blur-none";

/** The words with their white space after them: "The ", "engine\n\n", ... */
const tokenize = (text: string) => text.match(/\S+\s*/g) ?? [];

const REDUCED = "(prefers-reduced-motion: reduce)";
function subscribeReducedMotion(onChange: () => void) {
  const query = window.matchMedia(REDUCED);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}
const reducedMotion = () => window.matchMedia(REDUCED).matches;
const reducedMotionOnServer = () => false;

/**
 * How many words to show now. The reveal paces up to `target`; the count never goes back below what it
 * showed, unless the text has fewer words (`available`, a withdrawn text).
 */
function useRevealCount(target: number, available: number, streaming: boolean): number {
  const reduced = useSyncExternalStore(
    subscribeReducedMotion,
    reducedMotion,
    reducedMotionOnServer,
  );
  const [shown, setShown] = useState(() => (streaming ? 0 : target));
  const shownRef = useRef(shown);

  useEffect(() => {
    if (reduced) return;
    // A withdrawn text is shorter: start again from its end.
    if (shownRef.current > available) shownRef.current = available;
    if (shownRef.current >= target) return;
    let frame = 0;
    let last = performance.now();
    let carry = 0;
    const tick = (now: number) => {
      const seconds = Math.min(0.1, (now - last) / 1000);
      last = now;
      const waiting = target - shownRef.current;
      const pace = streaming
        ? BASE_WORDS_PER_S + waiting * CATCH_UP_PER_S
        : Math.max(END_WORDS_PER_S, waiting * CATCH_UP_PER_S);
      carry += pace * seconds;
      const step = Math.floor(carry);
      if (step > 0) {
        carry -= step;
        shownRef.current = Math.min(target, shownRef.current + step);
        setShown(shownRef.current);
      }
      if (shownRef.current < target) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, available, streaming, reduced]);

  return reduced ? available : Math.min(shown, available);
}

/**
 * Plain text in paragraphs (an empty line starts a new one), revealed word by word. `streaming`: more
 * text can come. The prompt asks the chat for plain text with no markup.
 */
export function RevealText({
  text,
  streaming,
  className,
  paragraphClassName,
}: {
  text: string;
  streaming: boolean;
  className?: string;
  paragraphClassName?: string;
}) {
  const words = tokenize(text);
  // While the text streams, its last word can still grow: it waits for the white space after it, so it
  // fades in one time. When the text stops for a moment (the chat writes a tool call), it shows anyway.
  const incomplete = streaming && text.length > 0 && !/\s$/.test(text);
  const [pausedAt, setPausedAt] = useState(-1);
  useEffect(() => {
    if (!incomplete) return;
    const timer = setTimeout(() => setPausedAt(text.length), PARTIAL_WAIT_MS);
    return () => clearTimeout(timer);
  }, [incomplete, text.length]);
  const ready = incomplete && pausedAt !== text.length ? words.length - 1 : words.length;
  const shown = useRevealCount(ready, words.length, streaming);

  const paragraphs: Array<{ start: number; words: string[] }> = [];
  let current: { start: number; words: string[] } = { start: 0, words: [] };
  words.slice(0, shown).forEach((word, index) => {
    const ends = /\n\s*\n/.test(word);
    current.words.push(ends ? word.trimEnd() : word);
    if (ends) {
      paragraphs.push(current);
      current = { start: index + 1, words: [] };
    }
  });
  if (current.words.length > 0) paragraphs.push(current);
  if (paragraphs.length === 0) return null;

  return (
    <div className={cn("space-y-3", className)}>
      {paragraphs.map((paragraph) => (
        // No `text-pretty`: it moves words between the last lines while new words come in.
        <p
          key={paragraph.start}
          className={cn("text-[0.9375rem] leading-7 whitespace-pre-line", paragraphClassName)}
        >
          {paragraph.words.map((word, index) => (
            <span key={paragraph.start + index} className={WORD}>
              {word}
            </span>
          ))}
        </p>
      ))}
    </div>
  );
}
