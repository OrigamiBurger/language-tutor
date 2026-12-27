/**
 * T-0f-6 — the `sseFetch` contract (registry: Frontend SSE transport) over
 * a mocked fetch + synthetic body reader (jsdom has no real streaming; the
 * real-browser leg is V-0f-1). Pins: chunk-boundary splits, CRLF/comment
 * tolerance, unknown-event ignoring, the three abort races, truncation,
 * non-2xx envelope mapping, and the in-band `error` event.
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { API_BASE, ApiError } from './client';
import { sseFetch, type StreamEvent } from './sse';

const encoder = new TextEncoder();

const ev = (name: string, data: unknown): string =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

interface MockReader {
  read: () => Promise<ReadableStreamReadResult<Uint8Array>>;
  cancel: () => Promise<void>;
  readonly cancelCalls: number;
}

function mockReader(
  chunks: string[],
  signal: AbortSignal | null | undefined,
  hang: boolean,
): MockReader {
  let i = 0;
  let cancelled = false;
  let cancelCalls = 0;
  let pendingReject: ((reason: unknown) => void) | null = null;
  const onAbort = () => {
    pendingReject?.(new DOMException('Aborted', 'AbortError'));
    pendingReject = null;
  };
  signal?.addEventListener('abort', onAbort, { once: true });
  return {
    get cancelCalls() {
      return cancelCalls;
    },
    read() {
      if (cancelled) return Promise.resolve({ done: true, value: undefined });
      if (i < chunks.length) {
        return Promise.resolve({ done: false, value: encoder.encode(chunks[i++]) });
      }
      if (!hang) return Promise.resolve({ done: true, value: undefined });
      // Hang until the abort fires — mirrors the real reader, which rejects
      // on abort (the contract's mid-body Stop path).
      return new Promise((_resolve, reject) => {
        pendingReject = reject;
        if (signal?.aborted) onAbort();
      });
    },
    cancel() {
      cancelCalls += 1;
      cancelled = true;
      signal?.removeEventListener('abort', onAbort);
      pendingReject = null;
      return Promise.resolve();
    },
  };
}

interface StreamPlan {
  chunks?: string[];
  /** Hang after the chunks once exhausted (default true). */
  hang?: boolean;
  /** Non-2xx leg: status + envelope body (client-side robustness). */
  http?: number;
  envelope?: unknown;
  jsonThrows?: boolean;
}

function stubStreamFetch(plans: StreamPlan[]) {
  const queue = [...plans];
  const readers: MockReader[] = [];
  const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
    const plan = (queue.length > 0 ? queue.shift() : plans[plans.length - 1]) as StreamPlan;
    if (plan.http !== undefined) {
      return Promise.resolve({
        ok: false,
        status: plan.http,
        json:
          plan.jsonThrows === true
            ? () => Promise.reject(new SyntaxError('Unexpected token'))
            : () => Promise.resolve(plan.envelope),
      });
    }
    const reader = mockReader(plan.chunks ?? [], init?.signal, plan.hang !== false);
    readers.push(reader);
    return Promise.resolve({
      ok: true,
      status: 200,
      body: { getReader: () => reader },
    });
  });
  vi.stubGlobal('fetch', fetchMock);
  return { fetchMock, readers };
}

async function capture(promise: Promise<unknown>): Promise<unknown> {
  return promise.catch((error: unknown) => error);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('sseFetch', () => {
  it('test_parses_split_chunks_with_0d_request_rules', async () => {
    const full =
      ev('metadata', { model: 'fake-model' }) +
      ev('delta', { text: 'he' }) +
      ev('delta', { text: 'llo' }) +
      ev('done', { finish: 'complete' });
    const { fetchMock } = stubStreamFetch([
      { chunks: [full.slice(0, 13), full.slice(13, 40), full.slice(40)] },
    ]);
    const events: StreamEvent[] = [];
    const controller = new AbortController();
    const result = await sseFetch('/api/llm/stream', { messages: [] }, controller.signal, (e) =>
      events.push(e),
    );
    expect(events).toEqual([
      { event: 'metadata', data: { model: 'fake-model' } },
      { event: 'delta', data: { text: 'he' } },
      { event: 'delta', data: { text: 'llo' } },
      { event: 'done', data: { finish: 'complete' } },
    ]);
    expect(result).toEqual({ stopped: false, deltas: 2 });
    // 0d's request rules: derived base + path, SSE Accept, no Authorization.
    const call = fetchMock.mock.calls[0];
    expect(call?.[0]).toBe(`${API_BASE}/api/llm/stream`);
    const headers = new Headers(call?.[1]?.headers);
    expect(headers.get('Accept')).toBe('text/event-stream');
    expect(headers.get('Authorization')).toBeNull();
    expect(call?.[1]?.method).toBe('POST');
    expect(call?.[1]?.body).toBe(JSON.stringify({ messages: [] }));
  });

  it('test_tolerates_crlf_and_comment_lines', async () => {
    const wire =
      ': keep-alive\r\n' +
      'event: metadata\r\ndata: {"model":"m"}\r\n\r\n' +
      'event: delta\r\ndata: {"text":"ok"}\r\n\r\n' +
      'event: done\r\ndata: {"finish":"complete"}\r\n\r\n';
    stubStreamFetch([{ chunks: [wire] }]);
    const events: StreamEvent[] = [];
    const result = await sseFetch('/api/llm/stream', {}, new AbortController().signal, (e) =>
      events.push(e),
    );
    expect(events.map((e) => e.event)).toEqual(['metadata', 'delta', 'done']);
    expect(result).toEqual({ stopped: false, deltas: 1 });
  });

  it('test_ignores_unknown_event_types', async () => {
    const wire =
      ev('metadata', { model: 'm' }) +
      'event: widget\ndata: {"x":1}\n\n' +
      ev('delta', { text: 'a' }) +
      ev('done', { finish: 'complete' });
    stubStreamFetch([{ chunks: [wire] }]);
    const events: StreamEvent[] = [];
    const result = await sseFetch('/api/llm/stream', {}, new AbortController().signal, (e) =>
      events.push(e),
    );
    expect(events.map((e) => e.event)).toEqual(['metadata', 'delta', 'done']);
    expect(result).toEqual({ stopped: false, deltas: 1 });
  });

  it('test_abort_mid_body_resolves_stopped', async () => {
    const { readers } = stubStreamFetch([
      {
        chunks: [
          ev('metadata', { model: 'm' }),
          ev('delta', { text: 'a' }),
          ev('delta', { text: 'b' }),
        ],
      },
    ]);
    const controller = new AbortController();
    const events: StreamEvent[] = [];
    const promise = sseFetch('/api/llm/stream', {}, controller.signal, (e) => events.push(e));
    await vi.waitFor(() => expect(events).toHaveLength(3)); // metadata + 2 deltas landed
    controller.abort(); // Stop mid-stream (the reader now hangs → rejects)
    await expect(promise).resolves.toEqual({ stopped: true, deltas: 2 });
    expect(readers[0].cancelCalls).toBeGreaterThan(0); // no dangling reader
  });

  it('test_abort_before_first_byte_resolves_stopped', async () => {
    // Already-aborted signal: never reaches fetch.
    const { fetchMock } = stubStreamFetch([{ chunks: [] }]);
    const pre = new AbortController();
    pre.abort();
    await expect(sseFetch('/api/llm/stream', {}, pre.signal, () => {})).resolves.toEqual({
      stopped: true,
      deltas: 0,
    });
    expect(fetchMock).not.toHaveBeenCalled();

    // Abort while the connect is in flight: fetch rejects with AbortError.
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise((_resolve, reject) => {
            init?.signal?.addEventListener(
              'abort',
              () => reject(new DOMException('Aborted', 'AbortError')),
              { once: true },
            );
          }),
      ),
    );
    const controller = new AbortController();
    const promise = sseFetch('/api/llm/stream', {}, controller.signal, () => {});
    controller.abort();
    await expect(promise).resolves.toEqual({ stopped: true, deltas: 0 });
  });

  it('test_abort_after_terminal_is_safe', async () => {
    const { readers } = stubStreamFetch([
      { chunks: [ev('metadata', { model: 'm' }), ev('done', { finish: 'complete' })] },
    ]);
    const controller = new AbortController();
    const promise = sseFetch('/api/llm/stream', {}, controller.signal, () => {});
    await expect(promise).resolves.toEqual({ stopped: false, deltas: 0 });
    controller.abort(); // after the terminal — nothing may throw or dangle
    expect(readers[0].cancelCalls).toBeGreaterThan(0);
  });

  it('test_truncation_throws_network_error', async () => {
    stubStreamFetch([
      { chunks: [ev('metadata', { model: 'm' }), ev('delta', { text: 'a' })], hang: false },
    ]);
    const error = await capture(
      sseFetch('/api/llm/stream', {}, new AbortController().signal, () => {}),
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('network_error');
    expect((error as ApiError).message).toBe('The connection dropped before the reply finished.');
  });

  it('test_non_2xx_envelope_maps_verbatim', async () => {
    stubStreamFetch([
      {
        http: 409,
        envelope: {
          error: {
            code: 'model_not_configured',
            message: 'Model settings are incomplete.',
            details: { field: 'base_url' },
          },
        },
      },
    ]);
    const error = await capture(
      sseFetch('/api/llm/stream', {}, new AbortController().signal, () => {}),
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('model_not_configured');
    expect((error as ApiError).message).toBe('Model settings are incomplete.');
    expect((error as ApiError).status).toBe(409);
    expect((error as ApiError).details).toEqual({ field: 'base_url' });

    // Unparseable non-2xx → unexpected_response with the status.
    stubStreamFetch([{ http: 503, jsonThrows: true }]);
    const second = await capture(
      sseFetch('/api/llm/stream', {}, new AbortController().signal, () => {}),
    );
    expect((second as ApiError).code).toBe('unexpected_response');
    expect((second as ApiError).status).toBe(503);
  });

  it('test_error_event_throws_inner_verbatim', async () => {
    const { readers } = stubStreamFetch([
      {
        chunks: [
          ev('metadata', { model: 'm' }),
          ev('error', {
            code: 'model_unreachable',
            message: "Can't reach the model endpoint.",
            details: {},
          }),
        ],
        hang: false,
      },
    ]);
    const events: StreamEvent[] = [];
    const error = await capture(
      sseFetch('/api/llm/stream', {}, new AbortController().signal, (e) => events.push(e)),
    );
    expect(events.at(-1)).toEqual({
      event: 'error',
      data: {
        code: 'model_unreachable',
        message: "Can't reach the model endpoint.",
        details: {},
      },
    });
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe('model_unreachable');
    expect((error as ApiError).message).toBe("Can't reach the model endpoint.");
    expect((error as ApiError).details).toEqual({});
    expect((error as ApiError).status).toBeNull(); // in-band over a 2xx transport
    expect(readers[0].cancelCalls).toBeGreaterThan(0); // no dangling reader
  });
});
