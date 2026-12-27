/**
 * Model connection panel (slice 0e): base URL, masked optional API key
 * (decision 12 touched-tracking — untouched means "keep stored"), model
 * picker with free-solo manual entry, temperature preset, Fetch/Test with
 * busy+cancel (decision 14), Save, a status banner with Retry (decisions
 * 3/15), and the remote-endpoint warning (decision 13).
 *
 * Everything goes through 0d's apiFetch/ApiError over `/api/...` paths —
 * the UI never contacts the model endpoint directly (G-1).
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  MenuItem,
  TextField,
  Typography,
} from '@mui/material';
import { useEffect, useRef, useState, type FormEvent } from 'react';

import { ApiError, apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';

export interface StoredModelSettings {
  base_url: string | null;
  api_key_set: boolean;
  model: string | null;
  temperature: TemperaturePreset | null;
}

export type TemperaturePreset = 'precise' | 'balanced' | 'creative';

export interface ModelStatus {
  configured: boolean;
  status: 'unknown' | 'ok' | 'unreachable' | 'auth_failed' | 'bad_response';
  model?: string | null;
  model_present?: boolean | null;
  latency_ms?: number | null;
  message?: string | null;
}

export interface TestConnectionResult {
  status: 'ok';
  model_present: boolean | null;
  latency_ms: number;
  message: string;
}

const TEMPERATURES: ReadonlyArray<{ value: TemperaturePreset; label: string }> = [
  { value: 'precise', label: 'Precise' },
  { value: 'balanced', label: 'Balanced' },
  { value: 'creative', label: 'Creative' },
];

const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);

/** Decision 5's accepted forms, client-side: http(s) base URL whose path
 *  is empty or `/v1` — a full `…/v1/chat/completions` URL is rejected. */
function isValidBaseUrl(raw: string): boolean {
  try {
    const url = new URL(raw.trim());
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return false;
    if (!url.hostname) return false;
    const path = url.pathname.replace(/\/+$/, '');
    return path === '' || path === '/v1';
  } catch {
    return false;
  }
}

function isLocalHost(raw: string): boolean {
  try {
    return LOCAL_HOSTS.has(new URL(raw.trim()).hostname);
  } catch {
    return false;
  }
}

/** Decision 7's branching: `details.reason` picks the specific message. */
function bannerMessage(error: ApiError): string {
  if (error.code === 'model_error') {
    const reason = error.details?.reason;
    if (reason === 'auth_failed') {
      return 'The endpoint rejected the API key. Check the key, then Retry.';
    }
    if (reason === 'bad_response') {
      return (
        'The endpoint did not return a model list. Check that the URL points at an ' +
        'OpenAI-compatible /v1 endpoint.'
      );
    }
  }
  if (error.code === 'model_unreachable') {
    return "Can't reach the model endpoint. Check that it is running, then Retry.";
  }
  if (error.code === 'model_not_configured') {
    return 'Model settings are incomplete — fill in the form and Save.';
  }
  return error.message;
}

interface FailedAction {
  error: ApiError;
  retry: () => void;
}

export function ModelConnectionPanel() {
  const queryClient = useQueryClient();
  const settingsQuery = useQuery({
    queryKey: queryKeys.settings.model(),
    queryFn: () => apiFetch<StoredModelSettings>('/api/settings/model'),
  });
  const statusQuery = useQuery({
    queryKey: queryKeys.model.status(),
    queryFn: () => apiFetch<ModelStatus>('/api/model-connection/status'),
    refetchInterval: 30_000,
  });

  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [keyTouched, setKeyTouched] = useState(false);
  const [removeKey, setRemoveKey] = useState(false);
  const [model, setModel] = useState('');
  const [temperature, setTemperature] = useState<TemperaturePreset>('balanced');
  const [models, setModels] = useState<string[]>([]);
  const [liveMessage, setLiveMessage] = useState('');
  const [failedAction, setFailedAction] = useState<FailedAction | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const hydrated = useRef(false);

  // Hydrate the form once from the stored settings (the form owns the
  // fields afterwards; saves refresh via invalidation).
  useEffect(() => {
    const data = settingsQuery.data;
    if (!data || hydrated.current) return;
    hydrated.current = true;
    setBaseUrl(data.base_url ?? '');
    setModel(data.model ?? '');
    if (data.temperature !== null) setTemperature(data.temperature);
  }, [settingsQuery.data]);

  const invalidate = (): void => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.settings.model() });
    void queryClient.invalidateQueries({ queryKey: queryKeys.model.status() });
  };

  /** Decision 12: api_key is sent only when the user typed into the field
   *  or clicked "Remove key" — otherwise the stored key is kept. */
  const keyBody = (): Record<string, unknown> => {
    if (removeKey) return { api_key: '' };
    if (keyTouched) return { api_key: apiKey };
    return {};
  };

  const saveMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<StoredModelSettings>('/api/settings/model', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setKeyTouched(false);
      setRemoveKey(false);
      setApiKey('');
      invalidate();
    },
  });

  const fetchMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<{ models: string[] }>('/api/model-connection/fetch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: abortRef.current?.signal,
      }),
    onSuccess: (data) => {
      setModels(data.models);
      setLiveMessage(`Fetched ${data.models.length} model(s).`);
      invalidate();
    },
  });

  const testMutation = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<TestConnectionResult>('/api/model-connection/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: abortRef.current?.signal,
      }),
    onSuccess: (data) => {
      setLiveMessage(data.message);
      invalidate();
    },
  });

  /** A cancel is the user's early exit (decision 14) — never an error. */
  const onError =
    (retry: () => void) =>
    (error: Error): void => {
      if (abortRef.current?.signal.aborted) return;
      setFailedAction({ error: error as ApiError, retry });
    };

  const runFetch = (): void => {
    abortRef.current = new AbortController();
    setFailedAction(null);
    fetchMutation.mutate(
      { base_url: baseUrl.trim(), ...keyBody() },
      { onError: onError(runFetch) },
    );
  };

  const runTest = (): void => {
    abortRef.current = new AbortController();
    setFailedAction(null);
    testMutation.mutate({ base_url: baseUrl.trim(), ...keyBody() }, { onError: onError(runTest) });
  };

  const cancelBusy = (): void => {
    abortRef.current?.abort();
  };

  const handleSave = (event?: FormEvent): void => {
    event?.preventDefault();
    setFailedAction(null);
    saveMutation.mutate(
      { base_url: baseUrl.trim(), model: model.trim(), temperature, ...keyBody() },
      { onError: onError(handleSave) },
    );
  };

  const bannerError =
    failedAction?.error ?? (statusQuery.error instanceof ApiError ? statusQuery.error : null);

  const handleRetry = (): void => {
    const retry = failedAction?.retry;
    setFailedAction(null);
    if (retry) retry();
    else void statusQuery.refetch();
  };

  const busy = fetchMutation.isPending || testMutation.isPending;
  const canSave = isValidBaseUrl(baseUrl) && model.trim() !== '' && !saveMutation.isPending;
  const unconfigured =
    settingsQuery.data !== undefined &&
    settingsQuery.data.base_url === null &&
    settingsQuery.data.model === null;
  const showRemoteWarning = baseUrl.trim() !== '' && !isLocalHost(baseUrl);

  return (
    <Box
      component="form"
      onSubmit={handleSave}
      noValidate
      sx={{ display: 'grid', gap: 2, maxWidth: 560 }}
    >
      {unconfigured && (
        <Typography data-testid="model-guidance" sx={{ color: 'text.secondary' }}>
          Connect a model endpoint to start chatting — e.g. Ollama at http://127.0.0.1:11434
        </Typography>
      )}

      <TextField
        label="Base URL"
        value={baseUrl}
        onChange={(event) => setBaseUrl(event.target.value)}
        error={baseUrl.trim() !== '' && !isValidBaseUrl(baseUrl)}
        helperText={
          baseUrl.trim() !== '' && !isValidBaseUrl(baseUrl)
            ? 'Enter the base URL, without /chat/completions.'
            : 'The base URL of an OpenAI-compatible endpoint (e.g. http://127.0.0.1:11434).'
        }
        fullWidth
      />

      <Box sx={{ display: 'grid', gap: 1 }}>
        <TextField
          label="API key (optional)"
          type="password"
          value={apiKey}
          onChange={(event) => {
            setApiKey(event.target.value);
            setKeyTouched(true);
            setRemoveKey(false);
          }}
          autoComplete="off"
          helperText={
            settingsQuery.data?.api_key_set
              ? removeKey
                ? 'The stored key will be removed on save.'
                : 'A key is stored — leave blank to keep it.'
              : 'No key stored. The key is kept on this machine and never logged.'
          }
          fullWidth
        />
        {settingsQuery.data?.api_key_set && (
          <Box>
            <Button
              size="small"
              onClick={() => {
                setRemoveKey(true);
                setKeyTouched(false);
                setApiKey('');
              }}
            >
              Remove key
            </Button>
          </Box>
        )}
      </Box>

      <Autocomplete
        freeSolo
        options={models}
        value={model}
        onInputChange={(_event, newValue) => setModel(newValue)}
        onChange={(_event, newValue) => setModel(newValue ?? '')}
        renderInput={(params) => (
          <TextField
            {...params}
            label="Model"
            helperText="Pick a fetched model or type any id."
            fullWidth
          />
        )}
      />

      <TextField
        select
        label="Temperature"
        value={temperature}
        onChange={(event) => setTemperature(event.target.value as TemperaturePreset)}
        sx={{ maxWidth: 220 }}
      >
        {TEMPERATURES.map((preset) => (
          <MenuItem key={preset.value} value={preset.value}>
            {preset.label}
          </MenuItem>
        ))}
      </TextField>

      {showRemoteWarning && (
        <Alert severity="warning" data-testid="remote-warning">
          This endpoint is not on this machine — prompts and the API key will be sent to it.
        </Alert>
      )}

      {bannerError !== null && (
        <Alert
          severity="error"
          role="status"
          data-testid="connection-banner"
          action={
            <Button color="inherit" size="small" onClick={handleRetry}>
              Retry
            </Button>
          }
        >
          {bannerMessage(bannerError)}
        </Alert>
      )}

      <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
        <Button
          variant="outlined"
          onClick={runFetch}
          disabled={busy || !isValidBaseUrl(baseUrl)}
          startIcon={fetchMutation.isPending ? <CircularProgress size={16} /> : undefined}
        >
          {fetchMutation.isPending ? 'Fetching…' : 'Fetch Available Models'}
        </Button>
        <Button
          variant="outlined"
          onClick={runTest}
          disabled={busy || !isValidBaseUrl(baseUrl)}
          startIcon={testMutation.isPending ? <CircularProgress size={16} /> : undefined}
        >
          {testMutation.isPending ? 'Testing…' : 'Test connection'}
        </Button>
        {busy && (
          <Button color="warning" onClick={cancelBusy}>
            Cancel
          </Button>
        )}
        <Button type="submit" variant="contained" disabled={!canSave}>
          {saveMutation.isPending ? 'Saving…' : 'Save'}
        </Button>
      </Box>

      <Box aria-live="polite" data-testid="op-result">
        {liveMessage}
      </Box>

      {models.length === 0 && fetchMutation.isSuccess && (
        <Typography sx={{ color: 'text.secondary' }}>
          No models found — pull one, then fetch again. Manual entry still works.
        </Typography>
      )}
    </Box>
  );
}
