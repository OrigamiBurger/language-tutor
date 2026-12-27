/**
 * 0f's streaming twin of `apiFetch` (registry: Frontend SSE transport).
 *
 * POSTs JSON to 0d's derived base, consumes the SSE body incrementally
 * (native fetch + ReadableStream + TextDecoder — no new dependency), and
 * mirrors 0c's parser tolerance rules: LF/CRLF, one optional space after
 * the colon, comment lines ignored, unknown event types ignored. Reuses
 * 0d's ApiError + envelope mapping — never re-types them.
 *
 * Contract (0f decision 3/5):
 * - non-2xx → ApiError from the envelope body (code verbatim), or
 *   `unexpected_response` when unparseable;
 * - `error` event → ApiError with the inner object verbatim (in-band, so
 *   `status` null);
 * - abort at any point before a terminal event → `{ stopped: true, deltas }`
 *   — never throws, never leaves a dangling reader;
 * - clean close without a terminal event → `network_error` (truncation);
 * - no resume semantics (0f decision 4).
 */

import {
  API_BASE,
  ApiError,
  NETWORK_ERROR_MESSAGE,
  UNEXPECTED_RESPONSE_MESSAGE,
  apiErrorFromEnvelope,
  extractEnvelope,
  type EnvelopeError,
} from './client';

export type StreamEvent =
  | { event: 'metadata'; data: { model: string } }
  | { event: 'delta'; data: { text: string } }
  | { event: 'done'; data: { finish: string } }
  | { event: 'error'; data: EnvelopeError };

const DROPPED_MESSAGE = 'The connection dropped before the reply finished.';
const ENVELOPE_FALLBACK_MESSAGE = 'Request failed.';

/** Parse one blank-line-separated block; null when ignorable (comment,
 *  unknown event, unparseable or shape-invalid payload). */
function parseBlock(block: string): StreamEvent | null {
  let name: string | null = null;
  const dataLines: string[] = [];
  for (const line of block.split('\n')) {
    if (!line || line.startsWith(':')) continue; // blank / comment keep-alive
    if (line.startsWith('event:')) {
      name = line.slice('event:'.length).trim();
    } else if (line.startsWith('data:')) {
      let payload = line.slice('data:'.length);
      if (payload.startsWith(' ')) payload = payload.slice(1); // one optional space
      dataLines.push(payload);
    }
    // Other fields (id:, retry:) — ignored (0c's tolerance rules).
  }
  if (name !== 'metadata' && name !== 'delta' && name !== 'done' && name !== 'error') {
    return null; // unknown event types are ignored (forward-compatible)
  }
  let data: unknown;
  try {
    data = JSON.parse(dataLines.join('\n'));
  } catch {
    return null; // unparseable payload — ignored, never surfaced as noise
  }
  if (typeof data !== 'object' || data === null) return null;
  const record = data as Record<string, unknown>;
  if (name === 'metadata' && typeof record.model !== 'string') return null;
  if (name === 'delta' && typeof record.text !== 'string') return null;
  if (name === 'done' && typeof record.finish !== 'string') return null;
  if (name === 'error' && typeof record.code !== 'string') return null;
  if (name === 'error') {
    return {
      event: 'error',
      data: {
        code: record.code as string,
        message: typeof record.message === 'string' ? record.message : ENVELOPE_FALLBACK_MESSAGE,
        details:
          typeof record.details === 'object' && record.details !== null
            ? (record.details as Record<string, unknown>)
            : {},
      },
    };
  }
  return { event: name, data } as StreamEvent;
}

export async function sseFetch(
  path: string,
  body: unknown,
  signal: AbortSignal,
  onEvent: (e: StreamEvent) => void,
): Promise<{ stopped: boolean; deltas: number }> {
  if (signal.aborted) return { stopped: true, deltas: 0 };

  let response: Response;
  try {
    response = await fetch(API_BASE + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    if (signal.aborted) return { stopped: true, deltas: 0 }; // abort before first byte
    throw new ApiError('network_error', NETWORK_ERROR_MESSAGE, null, {});
  }

  if (!response.ok) {
    let envelope: EnvelopeError | null = null;
    try {
      envelope = extractEnvelope(await response.json());
    } catch {
      envelope = null;
    }
    if (envelope !== null) throw apiErrorFromEnvelope(envelope, response.status);
    throw new ApiError('unexpected_response', UNEXPECTED_RESPONSE_MESSAGE, response.status, {});
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw new ApiError('unexpected_response', UNEXPECTED_RESPONSE_MESSAGE, response.status, {});
  }

  const decoder = new TextDecoder();
  let buffer = '';
  let deltas = 0;
  let terminal = false;
  try {
    while (true) {
      if (signal.aborted) return { stopped: true, deltas };
      let chunk: ReadableStreamReadResult<Uint8Array>;
      try {
        chunk = await reader.read();
      } catch {
        if (signal.aborted) return { stopped: true, deltas };
        if (terminal) return { stopped: false, deltas };
        throw new ApiError('network_error', DROPPED_MESSAGE, null, {});
      }
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true }).replace(/\r\n/g, '\n');
      let index = buffer.indexOf('\n\n');
      while (index !== -1 && !terminal) {
        const block = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const event = parseBlock(block);
        if (event !== null) {
          onEvent(event);
          if (event.event === 'delta') deltas += 1;
          else if (event.event === 'done') terminal = true;
          else if (event.event === 'error') {
            terminal = true;
            throw apiErrorFromEnvelope(event.data, null); // in-band: status null
          }
        }
        index = buffer.indexOf('\n\n');
      }
      if (terminal) break;
    }
    if (terminal) return { stopped: false, deltas };
    if (signal.aborted) return { stopped: true, deltas };
    throw new ApiError('network_error', DROPPED_MESSAGE, null, {}); // clean close, no terminal
  } finally {
    try {
      await reader.cancel(); // no dangling reader on any path
    } catch {
      // already closed / aborted — nothing to do
    }
  }
}
