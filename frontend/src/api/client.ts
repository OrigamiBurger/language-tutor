/**
 * 0d's typed API client over 0b's error envelope (slice doc decisions 5/6).
 *
 * - URL = API_BASE + path; callers pass 0b-prefixed paths (e.g. `/api/health`).
 * - Dev is absolute per 0b's CORS loop; prod is same-origin (Phase 6 serves
 *   the build from Django). No new env name is introduced (0a §5.3 stays
 *   closed) — the base is derived in code.
 * - The code union is 0b's closed set ∪ 0c's model codes ∪ the two
 *   client-only codes. Unknown/unparseable server codes degrade to
 *   `unexpected_response` (envelope message kept when parseable).
 * - No `Authorization` header is ever sent (0b decision 8 — the API key is
 *   server-side only). Logging carries code/path/status only, never bodies.
 */

export const API_BASE = import.meta.env.DEV ? 'http://127.0.0.1:8000' : '';

export type ServerErrorCode =
  | 'validation'
  | 'not_found'
  | 'method_not_allowed'
  | 'conflict'
  | 'db_unavailable'
  | 'storage_full'
  | 'internal'
  | 'model_unreachable'
  | 'model_timeout'
  | 'model_error'
  | 'model_not_configured';

export type ApiErrorCode = ServerErrorCode | 'network_error' | 'unexpected_response';

const SERVER_ERROR_CODES: ReadonlySet<string> = new Set<ServerErrorCode>([
  'validation',
  'not_found',
  'method_not_allowed',
  'conflict',
  'db_unavailable',
  'storage_full',
  'internal',
  'model_unreachable',
  'model_timeout',
  'model_error',
  'model_not_configured',
]);

export const NETWORK_ERROR_MESSAGE =
  "Can't reach the Tutor server. Is it running? (`make dev-backend`)";
export const UNEXPECTED_RESPONSE_MESSAGE = 'The server returned an unexpected response.';
const ENVELOPE_FALLBACK_MESSAGE = 'Request failed.';

/** 0b's inner envelope object (0f's SSE `error` event carries it verbatim;
 *  exported so `sse.ts` reuses the type instead of re-typing it). */
export interface EnvelopeError {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

/**
 * erasableSyntaxOnly forbids parameter properties, so the readonly fields
 * are declared and assigned explicitly (the slice doc's sketch is illustrative).
 */
export class ApiError extends Error {
  readonly code: ApiErrorCode;
  readonly status: number | null;
  readonly details: Record<string, unknown>;

  constructor(
    code: ApiErrorCode,
    message: string,
    status: number | null,
    details: Record<string, unknown>,
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function extractEnvelope(body: unknown): EnvelopeError | null {
  if (typeof body !== 'object' || body === null) return null;
  const error = (body as { error?: unknown }).error;
  if (typeof error !== 'object' || error === null) return null;
  const { code, message, details } = error as {
    code?: unknown;
    message?: unknown;
    details?: unknown;
  };
  if (typeof code !== 'string') return null;
  return {
    code,
    message: typeof message === 'string' ? message : ENVELOPE_FALLBACK_MESSAGE,
    details:
      typeof details === 'object' && details !== null ? (details as Record<string, unknown>) : {},
  };
}

/**
 * The envelope → ApiError mapping (0d's rule, reused by 0f's `sse.ts` for
 * both non-2xx bodies and in-band SSE `error` events — `status` null marks
 * an in-band failure over a 2xx transport).
 */
export function apiErrorFromEnvelope(envelope: EnvelopeError, status: number | null): ApiError {
  const code: ApiErrorCode = SERVER_ERROR_CODES.has(envelope.code)
    ? (envelope.code as ServerErrorCode)
    : 'unexpected_response';
  return new ApiError(code, envelope.message, status, envelope.details);
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has('Accept')) headers.set('Accept', 'application/json');

  let response: Response;
  try {
    response = await fetch(API_BASE + path, { ...init, headers });
  } catch {
    throw new ApiError('network_error', NETWORK_ERROR_MESSAGE, null, {});
  }

  let body: unknown = null;
  let parsed = false;
  try {
    body = await response.json();
    parsed = true;
  } catch {
    parsed = false;
  }

  if (response.ok) {
    if (!parsed) {
      // 204 No Content carries no body — success with a null result (2b's
      // DELETE is the first 204 emitter; 0d's rule otherwise).
      if (response.status === 204) {
        return null as T;
      }
      throw new ApiError('unexpected_response', UNEXPECTED_RESPONSE_MESSAGE, response.status, {});
    }
    return body as T;
  }

  const envelope = extractEnvelope(body);
  if (envelope !== null) {
    throw apiErrorFromEnvelope(envelope, response.status);
  }

  throw new ApiError('unexpected_response', UNEXPECTED_RESPONSE_MESSAGE, response.status, {});
}
