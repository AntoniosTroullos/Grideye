import Image from "next/image";

import { cn } from "@/lib/utils";

/**
 * The GRIDEYE logo: the eye in a square (user request, 2026-12-10). It is the file
 * public/brand/grideye-logo.svg, the same drawing as app/icon.svg. The logo has its own colours, so it
 * is an image and does not use the theme tokens. Without a title it is decoration: the word mark or a
 * label next to it gives the name.
 */
export function LogoMark({ className, title }: { className?: string; title?: string }) {
  return (
    <Image
      src="/brand/grideye-logo.svg"
      alt={title ?? ""}
      width={30}
      height={30}
      loading="eager"
      className={cn("size-7.5 shrink-0", className)}
    />
  );
}

/** The eye and the word mark. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      <span className="text-[0.95rem] font-bold tracking-[0.04em] text-foreground">GRIDEYE</span>
    </span>
  );
}
