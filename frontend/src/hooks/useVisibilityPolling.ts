import { useEffect, useRef } from 'react';

export interface VisibilityPollingOptions {
  /** Polling interval in milliseconds when healthy (default: 10,000 ms). */
  intervalMs?: number;
  /** Maximum exponential backoff delay in milliseconds (default: 60,000 ms). */
  maxBackoffMs?: number;
  /** Disable polling cleanly when false (e.g., user signed out or modal closed). */
  enabled?: boolean;
}

/**
 * Smart polling hook for hospital queues, admin lists, and family status pages:
 * - Pauses automatically when `document.hidden` is true.
 * - Cancels in-flight requests via `AbortController` on unmount or overlap.
 * - Applies exponential backoff on consecutive failures.
 * - Refreshes immediately when the tab becomes visible again.
 */
export function useVisibilityPolling(
  task: (signal: AbortSignal) => Promise<void>,
  { intervalMs = 10_000, maxBackoffMs = 60_000, enabled = true }: VisibilityPollingOptions = {},
): void {
  const taskRef = useRef(task);
  taskRef.current = task;

  useEffect(() => {
    if (!enabled) {
      return;
    }

    let cancelled = false;
    let timerId: number | undefined;
    let activeController: AbortController | null = null;
    let consecutiveErrors = 0;

    const clearTimer = () => {
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
        timerId = undefined;
      }
    };

    const scheduleNext = () => {
      if (cancelled || document.hidden) {
        return;
      }
      const delay = Math.min(intervalMs * 2 ** consecutiveErrors, maxBackoffMs);
      timerId = window.setTimeout(() => {
        void runOnce();
      }, delay);
    };

    const runOnce = async () => {
      if (cancelled || document.hidden) {
        return;
      }
      clearTimer();
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;

      try {
        await taskRef.current(controller.signal);
        consecutiveErrors = 0;
      } catch (err) {
        if ((err as { name?: string })?.name !== 'AbortError') {
          consecutiveErrors += 1;
        }
      } finally {
        if (activeController === controller) {
          activeController = null;
        }
        scheduleNext();
      }
    };

    const handleVisibilityChange = () => {
      if (document.hidden) {
        clearTimer();
        activeController?.abort();
      } else {
        void runOnce();
      }
    };

    document.addEventListener('visibilitychange', handleVisibilityChange);
    void runOnce();

    return () => {
      cancelled = true;
      clearTimer();
      activeController?.abort();
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, [intervalMs, maxBackoffMs, enabled]);
}
