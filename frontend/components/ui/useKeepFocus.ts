"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, type RefObject } from "react";

/**
 * Keep keyboard focus in place while a save disables or removes the focused control
 * (#48). Browsers move focus to the page when that happens. When `busy` ends, focus
 * returns to the same control or, if it is gone, to the container (which then needs
 * tabIndex -1). Focus the user moved elsewhere in the meantime is left alone.
 *
 * Disabled controls are remembered automatically; call the returned function first when
 * the action also removes the control.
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
    if (!target || document.activeElement !== document.body) return;
    if (target.isConnected) target.focus();
    if (document.activeElement === document.body) container.current?.focus();
  }, [busy, container]);

  return remember;
}
