/**
 * T-0e-7 / T-0e-8 / T-0e-10 — the model connection panel against a mocked
 * apiFetch (0d's client is the only network surface; the UI never contacts
 * the model endpoint directly — G-1).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { ApiError, apiFetch } from '../api/client';
import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import type { StoredModelSettings, TemperaturePreset } from './ModelConnectionPanel';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/client')>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);

type Handler = (init?: RequestInit) => unknown;

function mockRoutes(routes: Record<string, Handler>): void {
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const handler = routes[`${method} ${path}`];
    if (!handler) {
      return Promise.reject(new ApiError('not_found', `unmocked ${method} ${path}`, 404, {}));
    }
    return Promise.resolve(handler(init));
  });
}

const UNCONFIGURED: StoredModelSettings = {
  base_url: null,
  api_key_set: false,
  model: null,
  temperature: null,
};

const STATUS_UNKNOWN = { configured: false, status: 'unknown' };

const MODELS_RESULT = { models: ['llama3.1:8b', 'qwen2.5:7b'] };

const TEST_RESULT = {
  status: 'ok',
  model_present: true,
  latency_ms: 5,
  message: 'Connected to llama3.1:8b.',
};

beforeEach(() => {
  queryClient.clear();
  apiFetchMock.mockReset();
});

async function openModelPicker(): Promise<void> {
  await userEvent.setup().click(screen.getByRole('combobox', { name: /model/i }));
}

describe('ModelConnectionPanel', () => {
  it('test_configure_fetch_pick_persist', async () => {
    // Stateful store: PATCH applies decision 12's key semantics so the
    // post-save refetch (invalidation) shows what was persisted.
    let stored = { ...UNCONFIGURED };
    mockRoutes({
      'GET /api/settings/model': () => ({ ...stored }),
      'PATCH /api/settings/model': (init) => {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        if (body.api_key === undefined) {
          // untouched — the stored key stays
        } else if (body.api_key === '' || body.api_key === null) {
          stored = { ...stored, api_key_set: false };
        } else {
          stored = { ...stored, api_key_set: true };
        }
        stored = {
          ...stored,
          base_url: (body.base_url as string) ?? stored.base_url,
          model: (body.model as string) ?? stored.model,
          temperature: (body.temperature as TemperaturePreset) ?? stored.temperature,
        };
        return { ...stored };
      },
      'GET /api/model-connection/status': () => STATUS_UNKNOWN,
      'POST /api/model-connection/fetch': () => MODELS_RESULT,
      'POST /api/model-connection/test': () => TEST_RESULT,
    });

    const user = userEvent.setup();
    await renderApp('/settings');

    // Unconfigured empty state carries guidance (G-15).
    expect(await screen.findByTestId('model-guidance')).toHaveTextContent(
      /connect a model endpoint/i,
    );

    // Fetch populates the picker.
    await user.type(screen.getByLabelText(/base URL/i), 'http://127.0.0.1:11434');
    await user.click(screen.getByRole('button', { name: /fetch available models/i }));
    await openModelPicker();
    expect(await screen.findByRole('option', { name: 'llama3.1:8b' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'qwen2.5:7b' })).toBeInTheDocument();

    // Pick + Save persists the selection (settings query shows it after
    // invalidation → refetch).
    await user.click(screen.getByRole('option', { name: 'llama3.1:8b' }));
    await user.click(screen.getByRole('button', { name: /^save$/i }));
    await vi.waitFor(() => {
      const data = queryClient.getQueryData<{ model: string | null }>(['settings', 'model']);
      expect(data?.model).toBe('llama3.1:8b');
    });

    // The first PATCH carried the full field set and NO api_key (the
    // key field was never touched — decision 12).
    const patch = apiFetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(patch).toBeDefined();
    const body = JSON.parse(String(patch?.[1]?.body)) as Record<string, unknown>;
    expect(body).toMatchObject({
      base_url: 'http://127.0.0.1:11434',
      model: 'llama3.1:8b',
      temperature: 'balanced',
    });
    expect(body).not.toHaveProperty('api_key');

    // Manual entry of an unfetched id saves verbatim (free-solo).
    const modelInput = screen.getByRole('combobox', { name: /model/i });
    await user.clear(modelInput);
    await user.type(modelInput, 'custom-model:9');
    await user.click(screen.getByRole('button', { name: /^save$/i }));
    await vi.waitFor(() => {
      const patches = apiFetchMock.mock.calls.filter(([, init]) => init?.method === 'PATCH');
      const last = JSON.parse(String(patches[patches.length - 1]?.[1]?.body));
      expect(last.model).toBe('custom-model:9');
    });

    // Every call targets an /api/... path (G-1).
    for (const [path] of apiFetchMock.mock.calls) {
      expect(path).toMatch(/^\/api\//);
    }
  });

  it('test_specific_errors_and_remote_warning', async () => {
    // The status probe fails once with model_unreachable, then recovers —
    // the banner is specific and Retry re-issues the probe (decisions 3/15).
    let statusCalls = 0;
    mockRoutes({
      'GET /api/settings/model': () => UNCONFIGURED,
      'GET /api/model-connection/status': () => {
        statusCalls += 1;
        if (statusCalls === 1) {
          return Promise.reject(new ApiError('model_unreachable', 'down', 503, {}));
        }
        return STATUS_UNKNOWN;
      },
      'POST /api/model-connection/fetch': () =>
        Promise.reject(new ApiError('model_error', 'auth', 502, { reason: 'auth_failed' })),
      'POST /api/model-connection/test': () => TEST_RESULT,
    });

    const user = userEvent.setup();
    await renderApp('/settings');

    const banner = await screen.findByTestId('connection-banner');
    expect(banner).toHaveTextContent(/can't reach the model endpoint/i);
    expect(banner).toHaveAttribute('role', 'status');

    // Retry re-issues the probe; the recovered status clears the banner.
    await user.click(within(banner).getByRole('button', { name: /retry/i }));
    await vi.waitFor(() => expect(statusCalls).toBeGreaterThanOrEqual(2));
    await vi.waitFor(() =>
      expect(screen.queryByTestId('connection-banner')).not.toBeInTheDocument(),
    );

    // model_error + auth reason → the banner names the key.
    await user.type(screen.getByLabelText(/base URL/i), 'http://127.0.0.1:11434');
    await user.click(screen.getByRole('button', { name: /fetch available models/i }));
    const authBanner = await screen.findByTestId('connection-banner');
    expect(authBanner).toHaveTextContent(/rejected the api key/i);

    // model_not_configured → the incomplete-settings message.
    apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      if (method === 'POST' && path === '/api/model-connection/fetch') {
        return Promise.reject(new ApiError('model_not_configured', 'incomplete', 409, {}));
      }
      if (path === '/api/settings/model') return Promise.resolve(UNCONFIGURED);
      return Promise.resolve(STATUS_UNKNOWN);
    });
    await user.click(screen.getByRole('button', { name: /fetch available models/i }));
    const configBanner = await screen.findByTestId('connection-banner');
    expect(configBanner).toHaveTextContent(/incomplete/i);

    // Remote warning: non-localhost shows it, localhost does not
    // (decision 13 / SET-7 fragment).
    await user.clear(screen.getByLabelText(/base URL/i));
    await user.type(screen.getByLabelText(/base URL/i), 'https://example.com:8080');
    expect(await screen.findByTestId('remote-warning')).toHaveTextContent(/not on this machine/i);
    await user.clear(screen.getByLabelText(/base URL/i));
    await user.type(screen.getByLabelText(/base URL/i), 'http://127.0.0.1:11434');
    expect(screen.queryByTestId('remote-warning')).not.toBeInTheDocument();
  });

  it('test_keyboard_busy_and_live_results', async () => {
    // Fetch hangs until its signal aborts — the cancel path (decision 14).
    const signals: AbortSignal[] = [];
    mockRoutes({
      'GET /api/settings/model': () => UNCONFIGURED,
      'GET /api/model-connection/status': () => STATUS_UNKNOWN,
      'POST /api/model-connection/fetch': (init) =>
        new Promise((_resolve, reject) => {
          const signal = init?.signal;
          if (signal) signals.push(signal);
          signal?.addEventListener('abort', () =>
            reject(new DOMException('Aborted', 'AbortError')),
          );
        }),
      'POST /api/model-connection/test': () => TEST_RESULT,
    });

    const user = userEvent.setup();
    await renderApp('/settings');
    await screen.findByTestId('model-guidance');

    // Every input has an accessible name (G-10).
    expect(screen.getByLabelText(/base URL/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/api key/i)).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: /model/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/temperature/i)).toBeInTheDocument();

    // Fill valid values first — disabled buttons are skipped in tab order.
    const baseInput = screen.getByLabelText(/base URL/i);
    await user.type(baseInput, 'http://127.0.0.1:11434');
    await user.type(screen.getByRole('combobox', { name: /model/i }), 'fake-model');

    // Tab reaches the panel controls in visual order (G-9). Filter out
    // intervening stops (MUI select internals) and assert subsequence order.
    baseInput.focus();
    const tabbed: string[] = [];
    for (let i = 0; i < 12; i += 1) {
      await user.tab();
      const active = document.activeElement as
        | (HTMLElement & { labels?: { readonly length: number; [i: number]: HTMLLabelElement } })
        | null;
      // The MUI select's focus stop carries its value as textContent and
      // links the label via aria-labelledby — resolve both.
      const labelledBy = active?.getAttribute('aria-labelledby');
      const label =
        active?.labels?.[0]?.textContent ??
        (labelledBy ? document.getElementById(labelledBy)?.textContent : null) ??
        active?.textContent ??
        '';
      tabbed.push(label.trim());
    }
    const order = [
      'API key',
      'Model',
      'Temperature',
      'Fetch Available Models',
      'Test connection',
      'Save',
    ];
    const matched = tabbed.filter((label) => order.some((item) => label.includes(item)));
    let cursor = 0;
    for (const label of matched) {
      if (cursor < order.length && label.includes(order[cursor])) cursor += 1;
    }
    expect(cursor).toBe(order.length);

    // Enter submits the form once the fields are valid.
    const patchesBefore = apiFetchMock.mock.calls.filter(
      ([, init]) => init?.method === 'PATCH',
    ).length;
    baseInput.focus();
    await user.keyboard('{Enter}');
    await vi.waitFor(() => {
      const patches = apiFetchMock.mock.calls.filter(([, init]) => init?.method === 'PATCH').length;
      expect(patches).toBe(patchesBefore + 1);
    });

    // Fetch busy state: disabled while running, cancel aborts the signal,
    // and the cancel is not an error.
    await user.click(screen.getByRole('button', { name: /fetch available models/i }));
    const fetchButton = await screen.findByRole('button', { name: /fetching…/i });
    expect(fetchButton).toBeDisabled();
    const cancelButton = await screen.findByRole('button', { name: /cancel/i });
    await user.click(cancelButton);
    await vi.waitFor(() => expect(signals[0]?.aborted).toBe(true));
    await vi.waitFor(() =>
      expect(screen.queryByTestId('connection-banner')).not.toBeInTheDocument(),
    );

    // Test result is announced in the aria-live region (G-15/G-10).
    await user.click(screen.getByRole('button', { name: /test connection/i }));
    const region = await screen.findByTestId('op-result');
    expect(region).toHaveAttribute('aria-live', 'polite');
    expect(await within(region).findByText(/connected to llama3\.1:8b\./i)).toBeInTheDocument();
  });
});
