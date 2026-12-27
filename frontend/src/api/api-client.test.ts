import { afterEach, describe, expect, it, vi } from 'vitest';
import { API_BASE, ApiError, apiFetch } from './client';

/** The 11 server codes of the closed union (0b's set ∪ 0c's model codes),
 *  with their HTTP statuses as the backend maps them. */
const SERVER_CODES = [
  ['validation', 400],
  ['not_found', 404],
  ['method_not_allowed', 405],
  ['conflict', 409],
  ['db_unavailable', 503],
  ['storage_full', 507],
  ['internal', 500],
  ['model_unreachable', 503],
  ['model_timeout', 504],
  ['model_error', 502],
  ['model_not_configured', 409],
] as const;

function mockResponse(
  body: unknown,
  init: { ok?: boolean; status?: number; jsonThrows?: boolean } = {},
) {
  return {
    ok: init.ok ?? true,
    status: init.status ?? 200,
    json: () =>
      init.jsonThrows === true
        ? Promise.reject(new SyntaxError('Unexpected token'))
        : Promise.resolve(body),
  };
}

function stubFetch(response: unknown) {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

async function captureError(): Promise<unknown> {
  return apiFetch('/api/health').catch((error: unknown) => error);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('apiFetch', () => {
  it('returns parsed JSON for 2xx', async () => {
    stubFetch(mockResponse({ status: 'ok' }));
    await expect(apiFetch('/api/health')).resolves.toEqual({ status: 'ok' });
  });

  it.each(SERVER_CODES)('maps enveloped %s to its union member', async (code, status) => {
    stubFetch(
      mockResponse(
        { error: { code, message: `msg:${code}`, details: { k: 'v' } } },
        { ok: false, status },
      ),
    );
    const error = await captureError();
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe(code);
    expect((error as ApiError).status).toBe(status);
    expect((error as ApiError).message).toBe(`msg:${code}`);
    expect((error as ApiError).details).toEqual({ k: 'v' });
  });

  it('non-JSON body on a non-2xx → unexpected_response with the status', async () => {
    stubFetch(mockResponse(null, { ok: false, status: 502, jsonThrows: true }));
    const error = await captureError();
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('unexpected_response');
    expect((error as ApiError).status).toBe(502);
  });

  it('2xx without parseable JSON → unexpected_response', async () => {
    stubFetch(mockResponse(null, { ok: true, status: 200, jsonThrows: true }));
    const error = await captureError();
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('unexpected_response');
    expect((error as ApiError).status).toBe(200);
  });

  it('unknown future code degrades to unexpected_response, message kept', async () => {
    stubFetch(
      mockResponse(
        { error: { code: 'brand_new_code', message: 'server said this', details: {} } },
        { ok: false, status: 500 },
      ),
    );
    const error = await captureError();
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('unexpected_response');
    expect((error as ApiError).message).toBe('server said this');
    expect((error as ApiError).status).toBe(500);
  });

  it('fetch rejection → network_error with the user-safe message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    const error = await captureError();
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('network_error');
    expect((error as ApiError).message).toBe(
      "Can't reach the Tutor server. Is it running? (`make dev-backend`)",
    );
    expect((error as ApiError).status).toBeNull();
  });

  it('URL = base + path verbatim; Accept set; no Authorization header', async () => {
    const fetchMock = stubFetch(mockResponse({}));
    await apiFetch('/api/health');
    const call = fetchMock.mock.calls[0];
    expect(call?.[0]).toBe(`${API_BASE}/api/health`);
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get('Accept')).toBe('application/json');
    expect(headers.get('Authorization')).toBeNull();
  });
});
