export const recoverableStatuses: ReadonlySet<string>;
export function visibleImportRuns<T>(runs: T[]): T[];
export function importAction(status: string): string;
export function createRequestTracker(): {
  begin(): number;
  invalidate(): void;
  isCurrent(token: number): boolean;
};
export function createActionLock(): {
  isLocked(): boolean;
  run<T>(action: () => Promise<T>): Promise<{ started: true; value: T } | { started: false }>;
};
export function searchResultsFor<T>(
  query: string,
  resultQuery: string,
  results: T[] | null,
): T[] | null;
export function matchLabel(
  edition: { match?: string; course_number: string },
  query: string,
): string | null;
export function isNotFound(error: unknown): boolean;
export function createPollConnection(): {
  fail(reason: string): string;
  recover(): null;
  message(): string | null;
};

export function etaLabel(seconds: number | null | undefined, queued?: boolean): string;
export function queueGroups<T extends { status: string; progress: { queue_order?: number } }>(
  runs: T[],
): { queued: T[]; active: T[]; history: T[] };
