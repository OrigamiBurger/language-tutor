/**
 * Model-status indicator (0e decision 10 — internals replaced; placement
 * and `data-testid="model-status"` are 0d's, T-0d-9 stays green). Backed
 * by the `model.status` query with a 30 s poll (decision 4); clicking
 * navigates to /settings (G-9); the tooltip names the model and latency.
 * No data yet (loading/error/unconfigured) → 0d's "Model: not configured"
 * copy — the chip never renders an error toast for "model down" (that is
 * a state, decision 3).
 */

import { useQuery } from '@tanstack/react-query';
import { Chip, Tooltip } from '@mui/material';
import { useNavigate } from '@tanstack/react-router';

import { apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';
import type { ModelStatus } from '../settings/ModelConnectionPanel';

const LABELS: Record<string, string> = {
  unknown: 'Model: not configured',
  ok: 'Model: connected',
  unavailable: 'Model: unavailable',
  unreachable: 'Model: unreachable',
  auth_failed: 'Model: auth failed',
  bad_response: 'Model: bad response',
};

export function ModelStatusChip() {
  const navigate = useNavigate();
  const { data } = useQuery({
    queryKey: queryKeys.model.status(),
    queryFn: () => apiFetch<ModelStatus>('/api/model-connection/status'),
    refetchInterval: 30_000,
  });

  let state = 'unknown';
  if (data?.configured) {
    if (data.status === 'ok') {
      state = data.model_present === false ? 'unavailable' : 'ok';
    } else if (data.status === 'unreachable') {
      state = 'unreachable';
    } else if (data.status === 'auth_failed') {
      state = 'auth_failed';
    } else if (data.status === 'bad_response') {
      state = 'bad_response';
    }
  }

  const tooltip =
    data?.model !== undefined && data.model !== null
      ? `${data.model}${data.latency_ms != null ? ` · ${data.latency_ms} ms` : ''}`
      : LABELS[state];

  return (
    <Tooltip title={tooltip}>
      <Chip
        data-testid="model-status"
        component="button"
        onClick={() => void navigate({ to: '/settings' })}
        label={LABELS[state]}
        size="small"
        variant="outlined"
      />
    </Tooltip>
  );
}
