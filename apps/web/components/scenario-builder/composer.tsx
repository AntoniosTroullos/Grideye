"use client";

// The text box of the Scenario Builder: one line high, it grows with the text. Enter
// sends, Shift+Enter adds a line. While the chat answers, the button stops the answer. The same element is
// the box in the centre of the start and the box at the bottom of the chat, so that it can move between
// the two places (`scenario-studio.tsx`).
import { ArrowUp, Square } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useCallback, useId } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Send and Stop are one button that changes when the chat starts and ends. The keys make each icon a new
 * element, so the new icon comes in (opacity, scale and a small blur, 150 ms): the change is seen.
 */
const ICON_IN =
  "transition-[opacity,scale,filter] duration-150 ease-out-strong starting:scale-50 starting:opacity-0 starting:blur-[2px] motion-reduce:starting:scale-100";

export function Composer({
  value,
  onChange,
  onSend,
  onStop,
  enabled,
  busy,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  /** False: the server says that the chat is not available. */
  enabled: boolean;
  /** True while the chat answers. */
  busy: boolean;
  placeholder: string;
}) {
  const inputId = useId();
  const ready = enabled && !busy && value.trim().length > 0;

  // The box is the main control of the page, so it gets the focus. Not on a touch screen: there the
  // keyboard would open and cover the page.
  const focusOnMount = useCallback((node: HTMLTextAreaElement | null) => {
    if (node && window.matchMedia("(pointer: fine)").matches) node.focus();
  }, []);

  function send(event?: FormEvent) {
    event?.preventDefault();
    if (ready) onSend();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  return (
    <form onSubmit={send} aria-label="Message">
      <label htmlFor={inputId} className="sr-only">
        {placeholder}
      </label>
      <div
        className={cn(
          "flex items-end gap-1.5 rounded-xl border border-input py-1.5 pr-1.5 pl-3.5 transition-[border-color,box-shadow] duration-150 ease-out sm:gap-2 sm:pl-4",
          enabled
            ? "bg-card hover:border-input-hover focus-within:border-ring focus-within:ring-3 focus-within:ring-ring-soft"
            : "bg-muted",
        )}
      >
        <textarea
          ref={focusOnMount}
          id={inputId}
          rows={1}
          maxLength={2000}
          disabled={!enabled}
          placeholder={placeholder}
          className="block max-h-48 min-h-9 min-w-0 flex-1 resize-none bg-transparent py-1.5 text-base leading-6 text-foreground outline-none [field-sizing:content] placeholder:text-muted-foreground disabled:cursor-not-allowed max-sm:placeholder:text-sm"
          value={value}
          onChange={(change) => onChange(change.target.value)}
          onKeyDown={onKeyDown}
        />
        {busy ? (
          <Button
            type="button"
            variant="outline"
            size="icon-lg"
            aria-label="Stop the answer"
            title="Stop the answer"
            onClick={onStop}
          >
            <Square key="stop" aria-hidden="true" className={ICON_IN} />
          </Button>
        ) : (
          <Button type="submit" size="icon-lg" aria-label="Send" title="Send" disabled={!ready}>
            <ArrowUp key="send" aria-hidden="true" className={ICON_IN} />
          </Button>
        )}
      </div>
    </form>
  );
}
