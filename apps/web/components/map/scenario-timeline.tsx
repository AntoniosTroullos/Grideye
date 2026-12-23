"use client";

// The timeline of a simulation on the live map (`map-scenario-v4`): the bar at the bottom of the map.
// It says what the map shows now in one or two sentences (from the engine numbers), and it is the
// control of the playback: play and pause, one segment for each chapter (its width is its length), a
// playhead that a person can drag, the speed, and the view of the chapter.
// The fill of the segments and the playhead move on each frame. They are written to the elements
// directly from the clock (no React render for a frame); React renders only when the chapter, the hour
// of the market model or the state of the clock changes.
import { Crosshair, Pause, Play, RotateCcw } from "lucide-react";
import { type KeyboardEvent, type PointerEvent, useEffect, useRef } from "react";
import { type PlaybackClock, usePlayback } from "./playback";
import { Prose } from "./prose";
import { formatHour, formatSeconds } from "./scenario-format";
import {
  captionOf,
  chapterIndexAt,
  marketCaption,
  marketHourAt,
  progressIn,
  type SimulationScenario,
} from "./scenario-model";

const SPEEDS = [1, 2, 0.5];
/** An arrow key moves the playhead by this time. */
const KEY_STEP_MS = 500;

const ICON_BUTTON =
  "grid size-7 shrink-0 cursor-pointer place-items-center rounded-md text-foreground-soft hover:bg-muted hover:text-foreground active:bg-secondary-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

/**
 * What the playhead is at in the time of the scenario: the seconds after the loss, or the hour of the
 * market model. Two short lines with a fixed width, at the right of the sentence: the value changes on
 * each frame, and a fixed block keeps the sentence from moving. On a phone it is one line under it.
 */
function Readout({ scenario, clock }: { scenario: SimulationScenario; clock: PlaybackClock }) {
  const frequency = scenario.result.load_flow?.frequency ?? null;
  const text = usePlayback(clock, (c) => {
    const chapter = scenario.chapters[chapterIndexAt(scenario.chapters, c.t)];
    if (chapter?.id === "frequency" && frequency) {
      const end = frequency.timeline[frequency.timeline.length - 1]?.t_s ?? 900;
      const seconds = Math.round(progressIn(scenario, "frequency", c.t) ** 2 * end);
      return `${formatSeconds(seconds)}\nafter the loss`;
    }
    const hour = marketHourAt(scenario, c.t);
    if (hour !== null && scenario.market) {
      const iso = scenario.market.times[hour];
      const of = `Hour ${hour + 1} of ${scenario.market.hours}`;
      return iso ? `${formatHour(iso)}\n${of}` : of;
    }
    return "";
  });
  if (!text) return null;
  const [main, sub] = text.split("\n");
  // One line on a phone: "1.4 min after the loss", "Fri 11 Dec, 17:00 UTC · Hour 21 of 72".
  const joiner = sub?.startsWith("Hour") ? "before:content-['_·_']" : "before:content-['_']";
  return (
    <p className="shrink-0 text-xs leading-5 whitespace-nowrap text-muted-foreground tabular-nums sm:min-w-36 sm:text-right">
      <span className="text-foreground-soft sm:block">{main}</span>
      {sub ? <span className={`${joiner} sm:block sm:before:content-none`}>{sub}</span> : null}
    </p>
  );
}

function Caption({ scenario, clock }: { scenario: SimulationScenario; clock: PlaybackClock }) {
  const index = usePlayback(clock, (c) => chapterIndexAt(scenario.chapters, c.t));
  const hour = usePlayback(clock, (c) => marketHourAt(scenario, c.t) ?? -1);
  const chapter = scenario.chapters[index];
  if (!chapter) return null;
  const text =
    chapter.id === "market" && scenario.market && hour >= 0
      ? marketCaption(scenario.market, hour)
      : captionOf(scenario, chapter.id);
  return (
    // The text of a chapter comes in with a short fade. An hour of the market model changes the text
    // about ten times each second, so it has no fade: the key stays the same for the chapter.
    // At most two lines. The bar is fixed at the bottom of the map, so a sentence of one line makes
    // only its top edge lower: the controls stay in place.
    <p
      key={chapter.id}
      aria-live="polite"
      className="line-clamp-2 min-w-0 flex-1 text-sm leading-5 text-pretty text-foreground transition-[opacity,filter] duration-300 ease-out-strong starting:opacity-0 starting:blur-[2px] motion-reduce:starting:blur-none"
    >
      <Prose text={text} />
    </p>
  );
}

export function ScenarioTimeline({
  scenario,
  clock,
  onShowView,
}: {
  scenario: SimulationScenario;
  clock: PlaybackClock;
  /** Gives the view of the chapter back, after a person moved the map. */
  onShowView: () => void;
}) {
  const { chapters, duration } = scenario;
  const playing = usePlayback(clock, (c) => c.playing);
  const ended = usePlayback(clock, (c) => c.ended);
  const speed = usePlayback(clock, (c) => c.speed);
  const index = usePlayback(clock, (c) => chapterIndexAt(chapters, c.t));

  const track = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const segments = useRef<(HTMLDivElement | null)[]>([]);
  const fills = useRef<(HTMLDivElement | null)[]>([]);
  const playButton = useRef<HTMLButtonElement>(null);

  // The fill of each segment and the place of the playhead, from the clock, on each frame.
  useEffect(() => {
    const draw = () => {
      const t = clock.t;
      let x = 0;
      chapters.forEach((chapter, i) => {
        const share = Math.max(0, Math.min(1, (t - chapter.start) / chapter.duration));
        const fill = fills.current[i];
        if (fill) fill.style.transform = `scaleX(${share})`;
        const segment = segments.current[i];
        if (segment && (t >= chapter.start || i === 0)) {
          x = segment.offsetLeft + share * segment.offsetWidth;
        }
      });
      if (head.current) head.current.style.transform = `translateX(${x}px)`;
      track.current?.setAttribute("aria-valuenow", String(Math.round(t / 100) / 10));
    };
    draw();
    const stop = clock.subscribe(draw);
    const observer = new ResizeObserver(draw);
    if (track.current) observer.observe(track.current);
    return () => {
      stop();
      observer.disconnect();
    };
  }, [clock, chapters]);

  // The keyboard works at once: Space and Enter on the play button.
  useEffect(() => {
    playButton.current?.focus({ preventScroll: true });
  }, [scenario.id]);

  /** The time of the playback at a place of the pointer on the track. */
  const timeAt = (clientX: number): number => {
    let best = 0;
    for (let i = 0; i < chapters.length; i++) {
      const segment = segments.current[i];
      const chapter = chapters[i];
      if (!segment || !chapter) continue;
      const box = segment.getBoundingClientRect();
      if (clientX < box.left) break;
      const share = Math.max(0, Math.min(1, (clientX - box.left) / Math.max(1, box.width)));
      best = chapter.start + share * chapter.duration;
    }
    return best;
  };

  const drag = useRef(false);
  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = true;
    clock.seek(timeAt(event.clientX));
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (drag.current) clock.seek(timeAt(event.clientX));
  };
  const onPointerUp = (event: PointerEvent<HTMLDivElement>) => {
    drag.current = false;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const jump = (to: number) => {
      event.preventDefault();
      clock.seek(to);
    };
    if (event.key === "ArrowRight") {
      const next = chapters[index + 1];
      jump(event.shiftKey ? (next?.start ?? duration) : clock.t + KEY_STEP_MS);
    } else if (event.key === "ArrowLeft") {
      const here = chapters[index];
      const before = chapters[index - 1];
      // Shift: the start of this chapter, or of the chapter before when the playhead is at the start.
      const back = here && clock.t - here.start > 400 ? here.start : (before?.start ?? 0);
      jump(event.shiftKey ? back : clock.t - KEY_STEP_MS);
    } else if (event.key === "Home") jump(0);
    else if (event.key === "End") jump(duration);
    else if (event.key === " " && event.target === event.currentTarget) {
      event.preventDefault();
      clock.toggle();
    }
  };

  const current = chapters[index];

  return (
    <section
      aria-label="Simulation playback"
      className="pointer-events-auto rounded-lg border border-border-strong bg-card px-3.5 pt-3 pb-2.5 text-card-foreground shadow-sm"
    >
      <div className="flex items-start gap-4 max-sm:flex-col max-sm:gap-0.5">
        <Caption scenario={scenario} clock={clock} />
        <Readout scenario={scenario} clock={clock} />
      </div>

      {/* The play button, the bar of the track and the buttons have one middle line, 16 px down. */}
      <div className="mt-3 flex items-start gap-2.5">
        <button
          ref={playButton}
          type="button"
          onClick={() => clock.toggle()}
          aria-label={playing ? "Pause" : ended ? "Play again" : "Play"}
          title={playing ? "Pause" : ended ? "Play again" : "Play"}
          className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-full bg-primary text-primary-foreground hover:bg-primary-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:outline-none active:scale-95 motion-safe:transition-transform"
        >
          {playing ? (
            <Pause className="size-3.5" fill="currentColor" />
          ) : ended ? (
            <RotateCcw className="size-3.5" />
          ) : (
            <Play className="size-3.5 translate-x-px" fill="currentColor" />
          )}
        </button>

        {/* The chapters: one segment each. The whole track is one slider. */}
        <div
          ref={track}
          role="slider"
          tabIndex={0}
          aria-label="Playhead"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration / 100) / 10}
          aria-valuenow={0}
          aria-valuetext={current ? `${current.label}: ${current.note}` : undefined}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onKeyDown={onKeyDown}
          className="relative min-w-0 flex-1 cursor-pointer touch-none rounded-sm pt-[13px] select-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-4 focus-visible:outline-none"
        >
          <div className="flex gap-1">
            {chapters.map((chapter, i) => (
              <div
                key={chapter.id}
                ref={(node) => {
                  segments.current[i] = node;
                }}
                style={{ flexGrow: chapter.duration }}
                title={chapter.note}
                className="min-w-0 basis-0 sm:min-w-11"
              >
                <div className="h-1.5 overflow-hidden rounded-full bg-track">
                  <div
                    ref={(node) => {
                      fills.current[i] = node;
                    }}
                    className="h-full origin-left bg-primary"
                    style={{ transform: "scaleX(0)" }}
                  />
                </div>
                <div
                  className={`mt-1.5 truncate text-[11px] leading-none max-sm:hidden ${
                    i === index ? "font-semibold text-foreground" : "text-muted-foreground"
                  }`}
                >
                  {chapter.label}
                </div>
              </div>
            ))}
          </div>
          {/* A phone has no width for a name under each segment: one line names the chapter. The
              slider gives the same name to a screen reader (aria-valuetext). */}
          {current ? (
            <p aria-hidden="true" className="mt-1.5 truncate text-[11px] leading-none sm:hidden">
              <span className="font-semibold text-foreground">{current.label}</span>
              <span className="text-muted-foreground">
                {" "}
                · {index + 1} of {chapters.length}
              </span>
            </p>
          ) : null}
          {/* The playhead */}
          <div
            ref={head}
            aria-hidden="true"
            className="pointer-events-none absolute top-[11px] left-0 -ml-[5px] size-[10px] rounded-full bg-foreground ring-2 ring-card will-change-transform"
          />
        </div>

        {/* A phone keeps the play button and the track: the track needs the width. */}
        <div className="mt-0.5 flex shrink-0 items-center gap-0.5 max-sm:hidden">
          <button
            type="button"
            onClick={() => clock.setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length] ?? 1)}
            title="Speed of the playback"
            aria-label={`Speed of the playback: ${speed} times`}
            className={`${ICON_BUTTON} w-9 text-[11px] font-semibold tabular-nums`}
          >
            {speed}×
          </button>
          <button
            type="button"
            onClick={() => {
              clock.seek(0);
              clock.play();
            }}
            title="Play from the start"
            aria-label="Play from the start"
            className={ICON_BUTTON}
          >
            <RotateCcw className="size-3.5" />
          </button>
          <button
            type="button"
            onClick={onShowView}
            title="Show the area of this chapter"
            aria-label="Show the area of this chapter"
            className={ICON_BUTTON}
          >
            <Crosshair className="size-3.5" />
          </button>
        </div>
      </div>
    </section>
  );
}
