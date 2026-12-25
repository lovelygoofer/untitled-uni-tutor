"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, type RefObject } from "react";

/**
 * Keep keyboard focus in place while a save disables or removes the focused control
 * (#48). Browsers move focus to the page when that happens. When `busy` ends, focus
 * returns to the same control or, if it is gone, to the container (which then needs
 * tabIndex -1). Focus the user moved elsewhere in the meantime is left alone.
 *
 * Browsers differ in when they take focus from a disabled control: at once, or some time
 * later. So call the returned function before starting the save, and focus is checked
 * again shortly after it ends.
 */
export function useKeepFocus(container: RefObject<HTMLElement | null>, busy: boolean) {
  const last = useRef<HTMLElement | null>(null);
  const remember = useCallback(() => {
    const active = document.activeElement;
    if (active instanceof HTMLElement && container.current?.contains(active)) last.current = active;
  }, [container]);

  useLayoutEffect(() => {
    if (busy) remember();
  }, [busy, remember]);

  useEffect(() => {
    if (busy) return;
    const target = last.current;
    last.current = null;
    if (!target) return;
    const restore = () => {
      if (document.activeElement !== document.body) return;
      if (target.isConnected) target.focus();
      if (document.activeElement === document.body) container.current?.focus();
    };
    restore();
    const timer = setTimeout(restore, 50);
    return () => clearTimeout(timer);
  }, [busy, container]);

  return remember;
}
