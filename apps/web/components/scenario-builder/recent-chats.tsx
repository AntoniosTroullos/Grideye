// The history of the Scenario Builder: below the box of the
// start page, a separator line and a plain list of the newest chats (at most 5), the newest first. Each
// line opens the page of its chat. "See full history" opens all chats with a search box
// (`history-dialog.tsx`).
import type { ScenarioChatListItem } from "@grideye/shared";
import { cn } from "@/lib/utils";
import { ChatRow } from "./chat-row";
import { HistoryDialog } from "./history-dialog";

export function RecentChats({
  items,
  className,
}: {
  items: ScenarioChatListItem[];
  className?: string;
}) {
  if (items.length === 0) return null;
  return (
    <nav aria-labelledby="scenario-history" className={cn("border-t pt-4", className)}>
      <div className="flex items-baseline justify-between gap-4 px-2">
        <h2 id="scenario-history" className="text-xs leading-5 font-medium text-muted-foreground">
          Scenario history
        </h2>
        <HistoryDialog className="-mx-1 cursor-pointer rounded-sm px-1 text-xs leading-5 font-medium text-muted-foreground outline-none transition-colors duration-150 hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring-soft" />
      </div>
      <ul className="mt-1">
        {items.map((item) => (
          <li key={item.id}>
            <ChatRow item={item} />
          </li>
        ))}
      </ul>
    </nav>
  );
}
