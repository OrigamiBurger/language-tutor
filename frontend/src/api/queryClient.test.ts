import { describe, expect, it } from 'vitest';
import { ApiError } from './client';
import { queryClient, queryKeys } from './queryClient';

describe('query defaults + key convention', () => {
  it('pins decision 7 defaults', () => {
    const queries = queryClient.getDefaultOptions().queries;
    expect(queries?.staleTime).toBe(30_000);
    expect(queries?.refetchOnWindowFocus).toBe(false);
    const retry = queries?.retry as (failureCount: number, error: Error) => boolean;
    const network = new ApiError('network_error', 'down', null, {});
    // One retry for network_error only; everything else surfaces to the user.
    expect(retry(0, network)).toBe(true);
    expect(retry(1, network)).toBe(false);
    expect(retry(0, new ApiError('internal', 'boom', 500, {}))).toBe(false);
    expect(retry(0, new Error('plain'))).toBe(false);
  });

  it('exports the queryKeys feature-first factory', () => {
    expect(queryKeys.model.all()).toEqual(['model', 'all']);
    expect(queryKeys.model.detail({ id: 3 })).toEqual(['model', 'detail', { id: 3 }]);
    expect(queryKeys.session.turns({ sessionId: 's-1' })).toEqual([
      'session',
      'turns',
      { sessionId: 's-1' },
    ]);
  });
});
