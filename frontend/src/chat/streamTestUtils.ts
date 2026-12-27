/**
 * Shared fetch stub for the chat tests (slice 1c). jsdom has no real fetch
 * streaming, so the mocked streams use 0f's T-0f-6 synthetic body-reader
 * pattern (the real-browser leg is V-1c-1). Routes by URL: stream POSTs
 * consume an SSE plan queue; JSON routes (detail/PATCH/create/by-id) take
 * canned response entries; the model-status chip's poll is stubbed so every
 * page test passes through it (0e decision 4).
 */

import { vi } from 'vitest';

export const encoder = new TextEncoder();

export const ev = (name: string, data: unknown): string =>
  `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

export interface SSEPlan {
  chunks?: string[];
  /** Hang after the chunks once exhausted (default true — the connection stays open). */
  hang?: boolean;
  /** Non-2xx leg: status + envelope body. */
  http?: number;
  envelope?: unknown;
  jsonThrows?: boolean;
  /** Fetch-level rejection (backend down). */
  reject?: boolean;
}

export interface ResponseEntry {
  status?: number; // default 200
  body?: unknown;
  /** Fetch-level rejection (backend down). */
  reject?: boolean;
}

interface MockReader {
  read: () => Promise<ReadableStreamReadResult<Uint8Array>>;
  cancel: () => Promise<void>;
  readonly cancelCalls: number;
}

export function mockReader(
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

export interface ChatStubConfig {
  /** Queue for POST /api/sessions/{id}/messages|regenerate (last repeats). */
  streams?: SSEPlan[];
  /** GET /api/sessions/{id} — queue (last repeats) or per-call responder. */
  detail?: ReadonlyArray<ResponseEntry> | ((call: number) => ResponseEntry);
  /** Keep the detail query pending forever (skeleton leg). */
  detailPending?: boolean;
  /** PATCH /api/sessions/{id} — queue (last repeats). */
  patch?: ReadonlyArray<ResponseEntry>;
  /** POST /api/sessions (create). */
  create?: ResponseEntry;
  /** GET /api/sessions (list — 1e). Queue (last repeats) or per-call
   *  responder; the default `{ body: [] }` keeps non-list renders quiet. */
  list?: ReadonlyArray<ResponseEntry> | ((call: number) => ResponseEntry);
  /** Keep the list query pending forever (skeleton leg). */
  listPending?: boolean;
  /** GET /api/messages/{id} — by id. */
  byId?: Record<string, ResponseEntry>;
}

export interface ChatStub {
  fetchMock: ReturnType<typeof vi.fn>;
  readers: MockReader[];
  streamCalls(): Array<[string, RequestInit?]>;
  patchCalls(): Array<[string, RequestInit?]>;
  createCalls(): Array<[string, RequestInit?]>;
  listCalls(): Array<[string, RequestInit?]>;
  byIdCalls(): Array<[string, RequestInit?]>;
}

const NOT_FOUND: ResponseEntry = {
  status: 404,
  body: { error: { code: 'not_found', message: 'Not found.', details: {} } },
};

function entryToResponse(entry: ResponseEntry): Promise<unknown> {
  if (entry.reject === true) return Promise.reject(new TypeError('Failed to fetch'));
  const status = entry.status ?? 200;
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(entry.body),
  });
}

export function stubChatFetch(config: ChatStubConfig): ChatStub {
  const streamQueue = [...(config.streams ?? [])];
  const patchQueue = [...(config.patch ?? [])];
  const detailQueue = Array.isArray(config.detail) ? [...config.detail] : [];
  const listQueue = Array.isArray(config.list) ? [...config.list] : [];
  let lastPatch: ResponseEntry | undefined;
  let lastDetail: ResponseEntry | undefined;
  let lastList: ResponseEntry | undefined;
  let listCallCount = 0;
  const readers: MockReader[] = [];
  const calls: Array<[string, RequestInit?]> = [];
  let detailCalls = 0;

  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    calls.push([url, init]);
    if (url.includes('/api/model-connection/status')) {
      return entryToResponse({ body: { configured: false, status: 'unknown' } });
    }
    const method = init?.method ?? 'GET';
    if (method === 'POST' && /\/api\/sessions\/\d+\/(messages|regenerate)$/.test(url)) {
      const plans = config.streams ?? [];
      const plan = (streamQueue.length > 0 ? streamQueue.shift() : plans[plans.length - 1]) as
        SSEPlan | undefined;
      if (plan === undefined) return Promise.reject(new Error(`no stream plan for ${url}`));
      if (plan.reject === true) return Promise.reject(new TypeError('Failed to fetch'));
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
      return Promise.resolve({ ok: true, status: 200, body: { getReader: () => reader } });
    }
    if (method === 'POST' && /\/api\/sessions$/.test(url)) {
      return entryToResponse(config.create ?? { body: { id: 42 } });
    }
    if (method === 'PATCH' && /\/api\/sessions\/\d+$/.test(url)) {
      if (patchQueue.length > 0) lastPatch = patchQueue.shift();
      return entryToResponse(lastPatch ?? { body: {} });
    }
    if (method === 'GET' && /\/api\/sessions(\?|$)/.test(url)) {
      if (config.listPending === true) return new Promise(() => {}); // never resolves
      if (typeof config.list === 'function') return entryToResponse(config.list(listCallCount++));
      if (listQueue.length > 0) lastList = listQueue.shift();
      return entryToResponse(lastList ?? { body: [] });
    }
    if (method === 'GET' && /\/api\/messages\/\d+$/.test(url)) {
      const entry = config.byId?.[url.split('/').pop() ?? ''];
      return entryToResponse(entry ?? NOT_FOUND);
    }
    if (method === 'GET' && /\/api\/sessions\/\d+$/.test(url)) {
      if (config.detailPending === true) return new Promise(() => {}); // never resolves
      if (typeof config.detail === 'function') return entryToResponse(config.detail(detailCalls++));
      if (detailQueue.length > 0) lastDetail = detailQueue.shift();
      return entryToResponse(lastDetail ?? { body: {} });
    }
    return entryToResponse(NOT_FOUND);
  });
  vi.stubGlobal('fetch', fetchMock);

  const matching = (test: (url: string, init?: RequestInit) => boolean) =>
    calls.filter(([url, init]) => test(url, init)) as Array<[string, RequestInit?]>;
  return {
    fetchMock,
    readers,
    streamCalls: () => matching((url) => /\/api\/sessions\/\d+\/(messages|regenerate)$/.test(url)),
    patchCalls: () => matching((_url, init) => (init?.method ?? 'GET') === 'PATCH'),
    createCalls: () =>
      matching((url, init) => (init?.method ?? 'GET') === 'POST' && /\/api\/sessions$/.test(url)),
    listCalls: () =>
      matching(
        (url, init) => (init?.method ?? 'GET') === 'GET' && /\/api\/sessions(\?|$)/.test(url),
      ),
    byIdCalls: () => matching((url) => /\/api\/messages\/\d+$/.test(url)),
  };
}

/** A message payload in 1b's documented shape (+ 1c's `versions` on
 *  assistant rows — the detail payload's shape; user rows carry no key). */
export function msg(
  id: number,
  seq: number,
  role: 'user' | 'assistant',
  text: string,
  extra: Partial<{
    stopped: boolean;
    superseded: boolean;
    revealed: boolean;
    created_at: string;
    versions: number[];
  }> = {},
): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    id,
    seq,
    role,
    text,
    origin: 'typed',
    stopped: extra.stopped ?? false,
    revealed: extra.revealed ?? false,
    superseded: extra.superseded ?? false,
    created_at: extra.created_at ?? `2026-12-27T00:00:0${seq}Z`,
  };
  if (role === 'assistant') payload.versions = extra.versions ?? [];
  return payload;
}

/** A session detail payload (1b's shape + 1c's `depth`; 1f adds the
 *  summary-field overrides the disclosure tests need). */
export function chatSession(
  messages: ReadonlyArray<Record<string, unknown>>,
  overrides: Partial<{
    depth: string;
    learning_stance: boolean;
    title: string;
    summary_text: string;
    summary_upto: number;
  }> = {},
): Record<string, unknown> {
  return {
    id: 1,
    mode: 'chat',
    title: overrides.title ?? '',
    title_is_manual: false,
    target_language: 'es-MX',
    origin: 'typed',
    learning_stance: overrides.learning_stance ?? true,
    depth: overrides.depth ?? 'standard',
    pinned: false,
    summary_text: overrides.summary_text ?? '',
    summary_upto: overrides.summary_upto ?? 0,
    created_at: '2026-12-27T00:00:00Z',
    updated_at: '2026-12-27T00:00:00Z',
    tags: [],
    message_count: messages.length,
    messages,
  };
}

/** A session-list item (1b's documented object minus `messages` —
 *  services.py's session_payload without the detail-only key; 1e). */
export function sessionSummary(
  id: number,
  overrides: Partial<{
    mode: string;
    title: string;
    title_is_manual: boolean;
    target_language: string;
    pinned: boolean;
    tags: string[];
    message_count: number;
    created_at: string;
    updated_at: string;
  }> = {},
): Record<string, unknown> {
  return {
    id,
    mode: overrides.mode ?? 'chat',
    title: overrides.title ?? '',
    title_is_manual: overrides.title_is_manual ?? false,
    target_language: overrides.target_language ?? 'es-MX',
    origin: 'typed',
    learning_stance: true,
    depth: 'standard',
    pinned: overrides.pinned ?? false,
    summary_text: '',
    summary_upto: 0,
    created_at: overrides.created_at ?? '2026-12-27T00:00:00Z',
    updated_at: overrides.updated_at ?? '2026-12-27T00:00:00Z',
    tags: overrides.tags ?? [],
    message_count: overrides.message_count ?? 2,
  };
}
