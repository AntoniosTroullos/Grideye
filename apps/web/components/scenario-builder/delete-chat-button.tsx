"use client";

// "Delete scenario" at the bottom of the scenario column, in its full width (user request, 2026-12-10;
// below 56rem at the bottom of the scenario sheet). It has no fill, only the red text, so it does not
// compete with "Run in map": a solid fill is for the hover only. The button opens a
// dialog that says what goes away, and only "Delete" in the dialog deletes: the chat, its scenarios
// (the engine runs with their market model and their PDF reports). Then the page goes to the start page
// of the Scenario Builder. The delete is a mutation (TanStack Query); the history and the lists of runs
// are read again after it.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { queryKeys } from "@/lib/queries/keys";
import { scenarioChatApi } from "@/lib/queries/scenario-chats";

const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : "The delete failed.";

function whatGoes(scenarios: number): string {
  if (scenarios === 0) return "This deletes the chat. It has no scenario.";
  const runs =
    scenarios === 1
      ? "its scenario, with the engine run, the market model and the PDF report"
      : `its ${scenarios} scenarios, with their engine runs, market models and PDF reports`;
  return `This deletes the chat and ${runs}. The live map and the event list will not show them.`;
}

export function DeleteChatButton({
  chatId,
  scenarios,
  disabled,
}: {
  chatId: string;
  /** The count of scenarios of the chat, for the text of the dialog. */
  scenarios: number;
  /** True while the chat answers: the answer would store the chat again. */
  disabled: boolean;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const remove = useMutation({
    mutationFn: () => scenarioChatApi.remove(chatId),
    onSuccess: () => {
      // The history, the scenario picker of the live map and the runs of an event read these lists.
      void queryClient.invalidateQueries({ queryKey: queryKeys.scenarioChats.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.scenarios.all });
      // Replace, so that Back does not open the page of the deleted chat. The start page reads its
      // history on the server: refresh, so that it does not come from the router cache.
      router.replace("/operations/scenarios");
      router.refresh();
    },
  });
  // The page stays for a moment after the delete, until the start page shows.
  const working = remove.isPending || remove.isSuccess;

  function change(next: boolean) {
    if (working) return;
    setOpen(next);
    if (!next) remove.reset();
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      {/* The red text has 4.6:1 on the page; on the tint of the hover the darker red keeps 6:1.
          Press: the Button scale is off for a trigger with aria-haspopup (a menu grows from it), but a
          dialog is not anchored to its trigger, so this button takes the press back: 0.98, because a
          button of the full column width moves more at the same ratio, with the 150 ms ease-out of the
          Button, and a deeper tint. With reduced motion only the tint stays. The focus ring has the
          solid red edge (4.6:1), because the pale tint alone is not visible on the page. */}
      <DialogTrigger
        render={
          <Button
            variant="ghost"
            className="w-full text-destructive hover:bg-critical-subtle hover:text-critical-hover focus-visible:border-critical focus-visible:ring-critical-subtle-hover active:scale-[0.98] active:bg-critical-subtle-hover active:text-critical-hover motion-reduce:active:scale-100 aria-expanded:bg-critical-subtle aria-expanded:text-critical-hover"
            disabled={disabled}
          />
        }
      >
        Delete scenario
      </DialogTrigger>
      <DialogContent showCloseButton={false} className="max-w-md p-5">
        <DialogTitle>Delete this scenario?</DialogTitle>
        <DialogDescription className="mt-2 leading-6 text-pretty">
          {whatGoes(scenarios)} You cannot undo this.
        </DialogDescription>
        {remove.isError ? (
          <p role="alert" className="mt-3 text-sm leading-6 text-critical">
            {messageOf(remove.error)}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end gap-2">
          <DialogClose render={<Button variant="outline" disabled={working} />}>Cancel</DialogClose>
          <Button
            className="bg-critical text-critical-foreground hover:bg-critical-hover focus-visible:border-critical-border focus-visible:ring-critical-subtle-hover"
            disabled={working}
            onClick={() => remove.mutate()}
          >
            {working ? "Deleting…" : "Delete"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
