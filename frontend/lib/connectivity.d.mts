export const OFFLINE_AI: string;
export const OFFLINE_IMPORT: string;
export function readOnline(nav: { onLine?: boolean } | null | undefined): boolean;
export function subscribeConnectivity(
  target: Pick<EventTarget, "addEventListener" | "removeEventListener"> | null | undefined,
  onChange: () => void,
): () => void;
export function connectivitySummary(online: boolean): { label: string; detail: string };
export function offlineNotice(online: boolean, notice?: string): string | null;
