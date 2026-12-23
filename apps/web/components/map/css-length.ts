/** The width in px of a CSS length (for example `var(--sidebar-width)`) in `parent`. */
export function lengthPx(parent: HTMLElement, length: string): number {
  const probe = document.createElement("div");
  probe.style.cssText = "position: absolute; visibility: hidden; height: 0";
  probe.style.width = length;
  parent.append(probe);
  const px = probe.getBoundingClientRect().width;
  probe.remove();
  return px;
}
