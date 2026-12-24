/**
 * One shared clock for deadline labels, shaped for React's useSyncExternalStore.
 * The time is read only when a view subscribes and on each tick, never while
 * rendering, so every label on a page is computed against the same instant.
 */
export function createClock({
  read = () => Date.now(),
  every = 30_000,
  start = (tick, ms) => setInterval(tick, ms),
  stop = (timer) => clearInterval(timer),
} = {}) {
  let now = 0;
  let timer = null;
  const listeners = new Set();
  const tick = () => {
    now = read();
    for (const listener of listeners) listener();
  };
  return {
    /** The last time read; 0 until the first subscriber. */
    now: () => now,
    subscribe(listener) {
      listeners.add(listener);
      if (timer === null) {
        timer = start(tick, every);
        tick();
      }
      return () => {
        listeners.delete(listener);
        if (!listeners.size && timer !== null) {
          stop(timer);
          timer = null;
        }
      };
    },
  };
}
