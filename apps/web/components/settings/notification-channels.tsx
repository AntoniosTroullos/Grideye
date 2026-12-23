"use client";

// The rows of the block "Notifications" of the Settings page (user request of 2026-12-11): one row for
// each channel of the alert bot, with a plain on/off switch; the page gives the heading. The API
// sends alerts and the daily digest only to the channels that are on (apps/api/app/alerts). A switch
// changes at once (an optimistic update); when the save fails, it goes back and a line says so.
import type { NotifyChannelSettings, NotifyChannelUpdate } from "@grideye/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { queryKeys } from "@/lib/queries/keys";
import { settingsApi, settingsQueries } from "@/lib/queries/settings";
import { NotificationChannelsSkeleton } from "./notification-channels-skeleton";

const KEY = queryKeys.settings.notifications();

export function NotificationChannels() {
  const queryClient = useQueryClient();
  const query = useQuery(settingsQueries.notifications());
  const change = useMutation({
    mutationKey: KEY,
    mutationFn: settingsApi.setNotifyChannel,
    onMutate: async ({ channel, enabled }: NotifyChannelUpdate) => {
      await queryClient.cancelQueries({ queryKey: KEY });
      const before = queryClient.getQueryData<NotifyChannelSettings>(KEY);
      if (before) {
        queryClient.setQueryData<NotifyChannelSettings>(KEY, {
          channels: before.channels.map((entry) =>
            entry.id === channel ? { ...entry, enabled } : entry,
          ),
        });
      }
      return { before };
    },
    onError: (_error, _update, context) => {
      if (context?.before) queryClient.setQueryData(KEY, context.before);
    },
    // Read the stored state again after the last change only, so that a later switch does not jump back.
    onSettled: () => {
      if (queryClient.isMutating({ mutationKey: KEY }) === 1) {
        void queryClient.invalidateQueries({ queryKey: KEY });
      }
    },
  });

  return (
    <>
      {query.isPending ? (
        <NotificationChannelsSkeleton />
      ) : query.isError && !query.data ? (
        <Alert variant="destructive" className="mt-4">
          <CircleAlert aria-hidden="true" />
          <AlertTitle>The notification settings did not load.</AlertTitle>
          <AlertDescription>
            <p>
              The GRIDEYE API gave no answer. Try again in a minute.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={query.isFetching}
              onClick={() => void query.refetch()}
            >
              {query.isFetching ? "Trying…" : "Try again"}
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <ul className="mt-4 divide-y overflow-hidden rounded-xl border bg-card">
          {query.data.channels.map((entry) => (
            <li key={entry.id}>
              <label className="flex h-12 cursor-pointer items-center justify-between gap-4 px-4 text-sm">
                <span>{entry.label}</span>
                <Switch
                  checked={entry.enabled}
                  onCheckedChange={(enabled) => change.mutate({ channel: entry.id, enabled })}
                />
              </label>
            </li>
          ))}
        </ul>
      )}

      {change.isError ? (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {change.error.message} The switch shows the stored state.
        </p>
      ) : null}
    </>
  );
}
