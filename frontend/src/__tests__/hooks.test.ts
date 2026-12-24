import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useDebouncedValue } from '../hooks/useDebouncedValue';
import { useVisibilityPolling } from '../hooks/useVisibilityPolling';

describe('resilience hooks', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('debounces rapid value changes', () => {
    const { result, rerender } = renderHook(({ val }) => useDebouncedValue(val, 250), {
      initialProps: { val: 'a' },
    });

    rerender({ val: 'ab' });
    rerender({ val: 'abc' });
    expect(result.current).toBe('a');

    act(() => {
      vi.advanceTimersByTime(249);
    });
    expect(result.current).toBe('a');

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current).toBe('abc');
  });

  it('backs off on errors, pauses when hidden, and aborts on unmount', async () => {
    const signals: AbortSignal[] = [];
    let fail = true;
    const task = vi.fn(async (signal: AbortSignal) => {
      signals.push(signal);
      if (fail) {
        throw new Error('transient');
      }
    });

    const { unmount } = renderHook(() =>
      useVisibilityPolling(task, { intervalMs: 1000, maxBackoffMs: 4000 }),
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(task).toHaveBeenCalledTimes(1);

    // First failure triggers 2000ms backoff (1000 * 2^1)
    await act(async () => {
      vi.advanceTimersByTime(1500);
      await Promise.resolve();
    });
    expect(task).toHaveBeenCalledTimes(1);

    fail = false;
    await act(async () => {
      vi.advanceTimersByTime(500);
      await Promise.resolve();
    });
    expect(task).toHaveBeenCalledTimes(2);

    // Hiding tab pauses future polls
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
      vi.advanceTimersByTime(10_000);
    });
    expect(task).toHaveBeenCalledTimes(2);

    // Showing tab triggers immediate refresh; keep it pending and verify unmount aborts it
    task.mockImplementationOnce(
      (signal: AbortSignal) =>
        new Promise<void>((_resolve, reject) => {
          signals.push(signal);
          signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
        }),
    );
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'));
      await Promise.resolve();
    });
    expect(task).toHaveBeenCalledTimes(3);

    unmount();
    expect(signals.at(-1)?.aborted).toBe(true);
  });
});
