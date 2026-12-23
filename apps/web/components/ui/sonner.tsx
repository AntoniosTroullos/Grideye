"use client";

// The one toast area of the app (Sonner), mounted once in the root layout. The toasts are headless
// (`toast.custom`), so each one brings its own look from the theme tokens. Top right, 0.75rem below the
// top bar (`h-12`), the same gap as the controls of the map.
import { Toaster as Sonner, type ToasterProps } from "sonner";

export function Toaster(props: ToasterProps) {
  return (
    <Sonner
      position="top-right"
      offset={{ top: "3.75rem", right: "0.75rem" }}
      mobileOffset={{ top: "3.75rem", right: "0.75rem", left: "0.75rem" }}
      gap={8}
      containerAriaLabel="Alerts"
      {...props}
    />
  );
}
