"use client";

// The live sign of a new Emergency on the map (user request, 2026-12-11). The map asks for the newest
// Emergency alerts (`alert-v1` severity 3, GET /api/alerts/emergency) every few seconds. The alerts
// that exist when the map opens are known; each later one slides in as a toast in the top right, the
// same moment that the API sends it to Slack. The toast stays until a person closes it. "Show on map"
// moves the map to the event and opens its panel. A staged demo event says
// that it is synthetic.
import type { EmergencyAlert } from "@grideye/shared";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { formatPlace } from "@/lib/format";
import { alertQueries } from "@/lib/queries/alerts";
import { queryKeys } from "@/lib/queries/keys";

const TIME_UTC = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  hour: "2-digit",
  minute: "2-digit",
});

function EmergencyToast({
  toastId,
  item,
  onShow,
}: {
  toastId: string | number;
  item: EmergencyAlert;
  onShow: (eventId: string) => void;
}) {
  const place = formatPlace(item.placeName, item.country);
  return (
    <div className="w-(--width) max-w-full rounded-lg border border-critical-border bg-card p-3.5 text-card-foreground shadow-lg">
      <div className="flex items-start gap-3">
        {/* A state that needs attention: a red dot and ink text. */}
        <span aria-hidden className="mt-1.5 size-2 shrink-0 rounded-full bg-critical" />
        <div className="min-w-0 flex-1">
          <p className="text-xs leading-5 text-muted-foreground">
            <span className="font-semibold text-foreground">Emergency</span> · new event ·{" "}
            {TIME_UTC.format(new Date(item.createdAt))} UTC
          </p>
          <p className="mt-0.5 text-sm leading-5 font-medium text-pretty">{item.headline}</p>
          {place ? <p className="mt-0.5 text-xs leading-5 text-foreground-soft">{place}</p> : null}
          {item.dataOrigin === "synthetic" ? (
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              Staged demo event: synthetic data, not a real incident.
            </p>
          ) : null}
          <div className="mt-2.5 flex items-center gap-2">
            <Button
              size="sm"
              onClick={() => {
                onShow(item.eventId);
                toast.dismiss(toastId);
              }}
            >
              Show on map
            </Button>
            <span className="text-xs text-muted-foreground">Sent to the alert channels</span>
          </div>
        </div>
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="Close"
          className="-mt-1 -mr-1 text-muted-foreground"
          onClick={() => toast.dismiss(toastId)}
        >
          <X />
        </Button>
      </div>
    </div>
  );
}

/**
 * Shows a toast for each Emergency alert that the API makes while the map is open. `onShow` gets
 * the event id when a person clicks "Show on map".
 */
export function useEmergencyToasts(onShow: (eventId: string) => void) {
  const queryClient = useQueryClient();
  const { data } = useQuery(alertQueries.emergency());
  // The alerts that are known. Null until the first answer: those alerts are not new.
  const seen = useRef<Set<string> | null>(null);
  // The newest callback, so that a toast that is already open calls the current one.
  const showRef = useRef(onShow);
  useEffect(() => {
    showRef.current = onShow;
  }, [onShow]);

  // A toast is a call to an outside system (Sonner), so it runs in an effect after the data changes.
  // The id of the toast is the id of the alert: a second call (Strict Mode) changes nothing.
  useEffect(() => {
    if (!data) return;
    if (seen.current === null) {
      seen.current = new Set(data.items.map((item) => item.alertId));
      return;
    }
    const known = seen.current;
    const fresh = data.items.filter((item) => !known.has(item.alertId)).reverse();
    if (fresh.length === 0) return;
    for (const item of fresh) {
      known.add(item.alertId);
      toast.custom(
        (id) => (
          <EmergencyToast toastId={id} item={item} onShow={(eventId) => showRef.current(eventId)} />
        ),
        { id: item.alertId, duration: Infinity },
      );
    }
    // The new event goes on the map, and the top bar counts it, without the wait of their own poll.
    void queryClient.invalidateQueries({ queryKey: queryKeys.events.map() });
    void queryClient.invalidateQueries({ queryKey: queryKeys.status.all });
  }, [data, queryClient]);
}
