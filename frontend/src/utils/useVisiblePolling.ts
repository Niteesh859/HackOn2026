import { useEffect } from 'react';

/** Reads the optional polling interval (default 4 s; Backend A polls every 3–5 s). */
export function getPollIntervalMs(fallback = 4000): number {
  const raw = Number(import.meta.env.VITE_POLL_INTERVAL_MS);
  return Number.isFinite(raw) && raw > 0 ? raw : fallback;
}

/**
 * Polls `callback` while `enabled`, with these Backend A rules:
 * - pauses while the tab is hidden and polls immediately when it becomes visible;
 * - never runs overlapping requests;
 * - stops (clears its timer) as soon as `enabled` becomes false or on unmount.
 */
export function useVisiblePolling(
  callback: () => Promise<void> | void,
  intervalMs: number,
  enabled: boolean,
): void {
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let timer: number | undefined;
    let inFlight = false;

    const clear = () => {
      if (timer !== undefined) {
        window.clearTimeout(timer);
        timer = undefined;
      }
    };

    const schedule = () => {
      clear();
      if (cancelled || document.hidden) return;
      timer = window.setTimeout(() => void tick(), intervalMs);
    };

    const tick = async () => {
      if (cancelled || document.hidden || inFlight) return;
      inFlight = true;
      try {
        await callback();
      } catch {
        // Callers surface their own error state.
      } finally {
        inFlight = false;
        schedule();
      }
    };

    const onVisibilityChange = () => {
      if (document.hidden) {
        clear();
      } else if (!inFlight) {
        clear();
        timer = window.setTimeout(() => void tick(), 0);
      }
    };

    schedule();
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      cancelled = true;
      clear();
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [callback, intervalMs, enabled]);
}
