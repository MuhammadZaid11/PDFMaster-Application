import { useCallback, useEffect, useState } from 'react';
import { ApiError, getHealth } from '../services/api';
import type { HealthResponse } from '../types/api';

export type HealthState =
  | { status: 'loading'; data: null; error: null }
  | { status: 'online'; data: HealthResponse; error: null }
  | { status: 'offline'; data: null; error: string };

export function useApiHealth() {
  const [state, setState] = useState<HealthState>({
    status: 'loading',
    data: null,
    error: null,
  });
  const [attempt, setAttempt] = useState(0);

  const retry = useCallback(() => {
    setState({ status: 'loading', data: null, error: null });
    setAttempt((count) => count + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    getHealth(controller.signal)
      .then((data) => {
        setState({ status: 'online', data, error: null });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        const message =
          err instanceof ApiError
            ? err.message
            : 'An unexpected error occurred while checking API health.';
        setState({ status: 'offline', data: null, error: message });
      });

    return () => controller.abort();
  }, [attempt]);

  return { state, retry };
}
