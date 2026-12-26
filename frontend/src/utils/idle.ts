/**
 * Run non-critical background work after the current page has had a chance to
 * paint and fetch its primary data. `delay` is the minimum wait; the callback
 * then runs when the browser is idle (or shortly after, depending on support).
 * Returns a cleanup function that cancels pending work on unmount.
 */
export function onIdle(callback: () => void, delay = 1200): () => void {
  if (typeof window === "undefined") return () => {};
  const requestIdle = (
    window as Window & {
      requestIdleCallback?: (
        cb: () => void,
        options?: { timeout: number },
      ) => number;
      cancelIdleCallback?: (id: number) => void;
    }
  ).requestIdleCallback;
  const cancelIdle = (
    window as Window & { cancelIdleCallback?: (id: number) => void }
  ).cancelIdleCallback;
  const wait = Math.max(150, delay);
  let cancelled = false;
  let idleId = 0;
  const run = () => {
    if (cancelled) return;
    if (typeof requestIdle === "function") {
      idleId = requestIdle(
        () => {
          if (!cancelled) callback();
        },
        { timeout: 400 },
      );
    } else {
      callback();
    }
  };
  const timer = window.setTimeout(run, wait);
  return () => {
    cancelled = true;
    window.clearTimeout(timer);
    if (idleId && typeof cancelIdle === "function") cancelIdle(idleId);
  };
}
