"use client";

// The chat button in the bottom right corner of the map. The button expands
// into a small window, a dialog that is not modal.
//
// - The window grows from the button in 250 ms: a clip changes from the shape of the button to the
//   window, with a fade. It closes into the button in 200 ms. With reduced motion, it only fades.
//   `components/map/map.css` has the sizes and the times (`[data-chat]`). The MapLibre controls move
//   up and down with the window there.
// - On open, the focus goes to the window. On close (the X button or Escape), the focus goes back to
//   the button.
//
// The chat is not connected yet: the answers with citations are Until then the window
// says so, and the text field is disabled. It shows no answer that GRIDEYE did not make.
import { ArrowUp, MessageCircle, X } from "lucide-react";
import { useId, useRef } from "react";
import { flushSync } from "react-dom";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function ChatWidget({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const windowId = useId();
  const titleId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const windowRef = useRef<HTMLDivElement>(null);

  const openChat = () => {
    flushSync(() => onOpenChange(true));
    windowRef.current?.focus();
  };

  const closeChat = () => {
    flushSync(() => onOpenChange(false));
    buttonRef.current?.focus();
  };

  return (
    <div className="absolute right-(--chat-inset) bottom-(--chat-inset) z-10 size-(--chat-button-size)">
      <Button
        ref={buttonRef}
        variant="outline"
        aria-expanded={open}
        aria-controls={windowId}
        aria-label="Open the chat"
        title="Open the chat"
        // The window covers the button while it is open.
        inert={open}
        onClick={openChat}
        className={cn(
          "absolute inset-0 size-full rounded-full bg-card text-primary shadow-md hover:bg-muted hover:text-primary [&_svg:not([class*='size-'])]:size-5",
          open && "opacity-0",
        )}
      >
        <MessageCircle />
      </Button>

      <div
        ref={windowRef}
        id={windowId}
        role="dialog"
        aria-labelledby={titleId}
        tabIndex={-1}
        inert={!open}
        onKeyDown={(event) => {
          if (event.key !== "Escape" || event.nativeEvent.isComposing) return;
          event.stopPropagation();
          closeChat();
        }}
        className={cn(
          "absolute right-0 bottom-0 h-(--chat-window-height) w-(--chat-window-width) flex-col overflow-hidden rounded-xl border bg-card text-card-foreground shadow-lg outline-none",
          "transition-[clip-path,opacity,display] transition-discrete ease-out motion-reduce:transition-[opacity,display]",
          "[clip-path:var(--chat-clip-open)]",
          open
            ? "flex duration-(--chat-open-duration) starting:opacity-0 motion-safe:starting:[clip-path:var(--chat-clip-button)]"
            : "hidden opacity-0 duration-(--chat-close-duration) motion-safe:[clip-path:var(--chat-clip-button)]",
        )}
      >
        <header className="flex shrink-0 items-center gap-2 border-b py-2 pr-2 pl-4">
          <MessageCircle aria-hidden="true" className="size-4 shrink-0 text-primary" />
          <h2 id={titleId} className="min-w-0 flex-1 truncate text-sm font-semibold">
            Ask GRIDEYE
          </h2>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Close the chat"
            title="Close the chat"
            onClick={closeChat}
          >
            <X />
          </Button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-5">
          <h3 className="text-base font-semibold">Ask about grid risks</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            The chat will answer questions about the events, the projects and the sites, with a link
            to each source that it uses.
          </p>
          <p className="mt-4 rounded-lg border border-dashed px-3 py-2.5 text-[0.8rem] leading-snug text-muted-foreground">
            <span className="font-medium text-foreground">Not connected yet.</span> The chat does
            not answer until the chat service is in place.
          </p>
        </div>

        <form
          className="flex shrink-0 flex-col gap-2 border-t p-3"
          onSubmit={(event) => event.preventDefault()}
        >
          <div className="flex items-end gap-2 rounded-xl border border-input bg-background py-1.5 pr-1.5 pl-3 opacity-60">
            <textarea
              rows={1}
              disabled
              placeholder="Ask about the events"
              aria-label="Question"
              // Below `md` the text is 16 px: with a smaller text, Safari on iOS zooms the page.
              className="min-w-0 flex-1 resize-none bg-transparent py-1 text-base leading-5 outline-none placeholder:text-muted-foreground md:text-sm"
            />
            <Button
              type="submit"
              size="icon-sm"
              disabled
              aria-label="Send"
              title="Send"
              className="rounded-lg"
            >
              <ArrowUp />
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
