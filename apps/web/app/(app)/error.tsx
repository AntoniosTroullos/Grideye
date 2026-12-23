"use client"; // Error boundaries must be Client Components (file convention `error`).

import { CircleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";

export default function ErrorPage({ retry }: { error: unknown; retry: () => void }) {
  return (
    // The root layout has no padding (the map fills it), so the error page has its own.
    <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-10">
      <Alert variant="destructive">
        <CircleAlert aria-hidden="true" />
        <AlertTitle>This page did not load.</AlertTitle>
        <AlertDescription>
          <p>An error occurred while the page loaded its data. Try again.</p>
          <Button type="button" variant="outline" size="sm" onClick={() => retry()}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    </div>
  );
}
