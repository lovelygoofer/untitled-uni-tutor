export function createClock<T = ReturnType<typeof setInterval>>(options?: {
  read?: () => number;
  every?: number;
  start?: (tick: () => void, ms: number) => T;
  stop?: (timer: T) => void;
}): {
  now(): number;
  subscribe(listener: () => void): () => void;
};
