"use client";

import { useCallback, useSyncExternalStore } from "react";

import {
  COMMANDS,
  desktopInvoke,
  pollInterval,
  type Invoke,
  type UpdateStatus,
} from "@/lib/updates.mjs";

/**
 * Shared view of the desktop shell's update status. One poller serves every
 * component; it runs only in the desktop app and only while something is mounted.
 */
let status: UpdateStatus | null = null;
let actionError: string | null = null;
const listeners = new Set<() => void>();
let timer: ReturnType<typeof setTimeout> | undefined;

function publish(next: UpdateStatus | null, error: string | null = actionError) {
  status = next;
  actionError = error;
  snapshot = { status, actionError };
  listeners.forEach((listener) => listener());
}

let snapshot: { status: UpdateStatus | null; actionError: string | null } = { status, actionError };
const SERVER_SNAPSHOT = { status: null, actionError: null };

function invoke(): Invoke | null {
  return typeof window === "undefined" ? null : desktopInvoke(window);
}

async function refresh() {
  const call = invoke();
  if (!call) return;
  try {
    publish(await call<UpdateStatus>(COMMANDS.status));
  } catch {
    // The shell refused or is closing; keep the last status.
  }
  schedule();
}

function schedule() {
  clearTimeout(timer);
  if (listeners.size) timer = setTimeout(refresh, pollInterval(status));
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  if (listeners.size === 1) void refresh();
  return () => {
    listeners.delete(listener);
    if (!listeners.size) clearTimeout(timer);
  };
}

async function run(command: string, args?: Record<string, unknown>) {
  const call = invoke();
  if (!call) return;
  try {
    publish(await call<UpdateStatus>(command, args), null);
  } catch (error) {
    publish(
      status,
      typeof error === "string" ? error : "The desktop app couldn't do that. Try again.",
    );
  }
  schedule();
}

export function useAppUpdates() {
  const current = useSyncExternalStore(
    subscribe,
    () => snapshot,
    () => SERVER_SNAPSHOT,
  );
  const available = current.status?.availableVersion ?? null;
  return {
    status: current.status,
    actionError: current.actionError,
    check: useCallback(() => run(COMMANDS.check), []),
    install: useCallback(() => {
      if (available) void run(COMMANDS.install, { version: available });
    }, [available]),
    postpone: useCallback(() => run(COMMANDS.postpone), []),
    dismissOutcome: useCallback(() => run(COMMANDS.dismissOutcome), []),
  };
}
