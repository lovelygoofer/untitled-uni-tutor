"use client";

import { useSyncExternalStore } from "react";

import { createClock } from "@/lib/clock.mjs";

const clock = createClock();
const beforeHydration = () => 0;

/**
 * The current time for deadline labels, updated while the page stays open. It is 0
 * until the component has mounted, so call it in the view that loads the assignments:
 * the clock is then running before any deadline is shown.
 */
export function useDeadlineClock(): number {
  return useSyncExternalStore(clock.subscribe, clock.now, beforeHydration);
}
