/**
 * 0d's QueryClient defaults + query-key convention (slice doc decision 7).
 *
 * Local single-user app: no refetch storms, and 4xx/5xx get the user-visible
 * retry G-8 asks for instead of silent auto-retry — the single exception is
 * one retry for `network_error`. Feature keys are owned by the slices that
 * introduce them (0e introduces `model`); 0d ships the convention only.
 */

import { QueryClient } from '@tanstack/react-query';

import { ApiError } from './client';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      retry: (failureCount: number, error: Error) =>
        error instanceof ApiError && error.code === 'network_error' && failureCount < 1,
    },
  },
});

export type QueryKeyFactory = (params?: Record<string, unknown>) => unknown[];

function featureKeys(feature: string): Record<string, QueryKeyFactory> {
  return new Proxy({} as Record<string, QueryKeyFactory>, {
    get: (_target, action: string) => (params?: Record<string, unknown>) =>
      params === undefined ? [feature, action] : [feature, action, params],
  });
}

/**
 * Convention: `queryKeys.<feature>.<action>(params)` → `[feature, action, params?]`.
 * The two-level proxy keeps the convention open — no feature namespace needs
 * to be declared here.
 */
export const queryKeys: Record<string, Record<string, QueryKeyFactory>> = new Proxy(
  {} as Record<string, Record<string, QueryKeyFactory>>,
  {
    get: (_target, feature: string) => featureKeys(feature),
  },
);
