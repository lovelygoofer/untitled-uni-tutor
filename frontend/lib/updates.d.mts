export type UpdateState =
  | "disabled"
  | "idle"
  | "checking"
  | "upToDate"
  | "available"
  | "downloading"
  | "installing"
  | "error";

export interface UpdateStatus {
  state: UpdateState;
  currentVersion: string;
  availableVersion: string | null;
  notes: string | null;
  published: string | null;
  downloaded: number;
  total: number | null;
  error: {
    stage: "check" | "download" | "verify" | "install";
    message: string;
    background: boolean;
  } | null;
  lastChecked: number | null;
  postponed: boolean;
  outcome: { kind: "updated" | "notInstalled"; from: string; to: string } | null;
}

export type Invoke = <T>(command: string, args?: Record<string, unknown>) => Promise<T>;
export type BannerAction = "install" | "postpone" | "dismiss";

export interface UpdateBanner {
  tone: "info" | "success" | "error";
  title: string;
  body: string;
  progress: number | null;
  actions: BannerAction[];
}

export interface UpdateSettings {
  tone: "ok" | "warning" | "error" | "neutral";
  label: string;
  detail: string | null;
  canCheck: boolean;
  canInstall: boolean;
  /** The detail explains a failure (show it as a notice). */
  problem: boolean;
}

export const COMMANDS: Readonly<{
  status: string;
  check: string;
  install: string;
  postpone: string;
  dismissOutcome: string;
}>;
export function desktopInvoke(win: unknown): Invoke | null;
export function isBusy(status: UpdateStatus | null | undefined): boolean;
export function pollInterval(status: UpdateStatus | null | undefined): number;
export function progress(status: UpdateStatus | null | undefined): {
  percent: number | null;
  label: string;
};
export function bannerFor(status: UpdateStatus | null | undefined): UpdateBanner | null;
export function settingsFor(status: UpdateStatus | null | undefined, now?: number): UpdateSettings;
