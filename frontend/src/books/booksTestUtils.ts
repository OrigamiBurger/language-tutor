/**
 * Shared fetch stub for the books tests (slice 2b). Mirrors
 * streamTestUtils' stubChatFetch (queue-then-repeat response entries,
 * per-call recorders) minus the SSE machinery — 2b has no streaming.
 * Routes by URL + method: GET /api/books (list), GET /api/series,
 * POST /api/books (create), PATCH/DELETE /api/books/{id},
 * PATCH/DELETE /api/series/{id}. The model-status chip's poll is stubbed
 * so every page test passes through it (0e decision 4).
 */

import { vi } from 'vitest';

import type { Book, Series } from './types';

export interface ResponseEntry {
  status?: number; // default 200
  body?: unknown;
  /** Fetch-level rejection (backend down). */
  reject?: boolean;
}

export interface BooksStubConfig {
  /** GET /api/books — queue (last repeats) or per-call responder. */
  books?: ReadonlyArray<ResponseEntry> | ((call: number) => ResponseEntry);
  /** Keep the books query pending forever (skeleton leg). */
  booksPending?: boolean;
  /** GET /api/series — queue (last repeats); default [] keeps renders quiet. */
  series?: ReadonlyArray<ResponseEntry>;
  /** POST /api/books (create) — queue (last repeats). */
  create?: ReadonlyArray<ResponseEntry>;
  /** PATCH /api/books/{id} — queue (last repeats). */
  patch?: ReadonlyArray<ResponseEntry>;
  /** DELETE /api/books/{id} — queue (last repeats); default 204. */
  del?: ReadonlyArray<ResponseEntry>;
}

export interface BooksStub {
  fetchMock: ReturnType<typeof vi.fn>;
  booksCalls(): Array<[string, RequestInit?]>;
  seriesCalls(): Array<[string, RequestInit?]>;
  createCalls(): Array<[string, RequestInit?]>;
  patchCalls(): Array<[string, RequestInit?]>;
  deleteCalls(): Array<[string, RequestInit?]>;
}

function entryToResponse(entry: ResponseEntry): Promise<unknown> {
  if (entry.reject === true) return Promise.reject(new TypeError('Failed to fetch'));
  const status = entry.status ?? 200;
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(entry.body),
  });
}

export function stubBooksFetch(config: BooksStubConfig): BooksStub {
  const booksQueue = Array.isArray(config.books) ? [...config.books] : [];
  const seriesQueue = [...(config.series ?? [])];
  const createQueue = [...(config.create ?? [])];
  const patchQueue = [...(config.patch ?? [])];
  const deleteQueue = [...(config.del ?? [])];
  let lastBooks: ResponseEntry | undefined;
  let lastSeries: ResponseEntry | undefined;
  let lastCreate: ResponseEntry | undefined;
  let lastPatch: ResponseEntry | undefined;
  let lastDelete: ResponseEntry | undefined;
  let booksCallCount = 0;
  const calls: Array<[string, RequestInit?]> = [];

  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    calls.push([url, init]);
    if (url.includes('/api/model-connection/status')) {
      return entryToResponse({ body: { configured: false, status: 'unknown' } });
    }
    const method = init?.method ?? 'GET';
    if (method === 'POST' && /\/api\/books$/.test(url)) {
      if (createQueue.length > 0) lastCreate = createQueue.shift();
      return entryToResponse(lastCreate ?? { body: { id: 42 } });
    }
    if (method === 'PATCH' && /\/api\/books\/\d+$/.test(url)) {
      if (patchQueue.length > 0) lastPatch = patchQueue.shift();
      return entryToResponse(lastPatch ?? { body: {} });
    }
    if (method === 'DELETE' && /\/api\/books\/\d+$/.test(url)) {
      if (deleteQueue.length > 0) lastDelete = deleteQueue.shift();
      return entryToResponse(lastDelete ?? { status: 204 });
    }
    if (method === 'GET' && /\/api\/books(\?|$)/.test(url)) {
      if (config.booksPending === true) return new Promise(() => {}); // never resolves
      if (typeof config.books === 'function') {
        return entryToResponse(config.books(booksCallCount++));
      }
      if (booksQueue.length > 0) lastBooks = booksQueue.shift();
      return entryToResponse(lastBooks ?? { body: [] });
    }
    if (method === 'GET' && /\/api\/series(\?|$)/.test(url)) {
      if (seriesQueue.length > 0) lastSeries = seriesQueue.shift();
      return entryToResponse(lastSeries ?? { body: [] });
    }
    if (method === 'PATCH' && /\/api\/series\/\d+$/.test(url)) {
      return entryToResponse({ body: {} });
    }
    if (method === 'DELETE' && /\/api\/series\/\d+$/.test(url)) {
      return entryToResponse({ status: 204 });
    }
    return entryToResponse({
      status: 404,
      body: { error: { code: 'not_found', message: 'Not found.', details: {} } },
    });
  });
  vi.stubGlobal('fetch', fetchMock);

  const matching = (test: (url: string, init?: RequestInit) => boolean) =>
    calls.filter(([url, init]) => test(url, init)) as Array<[string, RequestInit?]>;
  return {
    fetchMock,
    booksCalls: () =>
      matching((url, init) => (init?.method ?? 'GET') === 'GET' && /\/api\/books(\?|$)/.test(url)),
    seriesCalls: () =>
      matching((url, init) => (init?.method ?? 'GET') === 'GET' && /\/api\/series(\?|$)/.test(url)),
    createCalls: () =>
      matching((url, init) => (init?.method ?? 'GET') === 'POST' && /\/api\/books$/.test(url)),
    patchCalls: () =>
      matching(
        (url, init) => (init?.method ?? 'GET') === 'PATCH' && /\/api\/books\/\d+$/.test(url),
      ),
    deleteCalls: () =>
      matching(
        (url, init) => (init?.method ?? 'GET') === 'DELETE' && /\/api\/books\/\d+$/.test(url),
      ),
  };
}

/** A book payload in 2b's documented shape (services.py's book_payload;
 *  page_count/last_used_at are decision 7's placeholders). */
export function book(id: number, overrides: Partial<Book> = {}): Record<string, unknown> {
  return {
    id,
    title: overrides.title ?? `Book ${id}`,
    target_language: overrides.target_language ?? 'es-MX',
    cefr_level: overrides.cefr_level ?? 'A1',
    series_id: overrides.series_id ?? 1,
    series_name: overrides.series_name ?? 'Alpha',
    series_position: overrides.series_position ?? 1,
    description: overrides.description ?? '',
    page_count: overrides.page_count ?? 0,
    last_used_at: overrides.last_used_at ?? null,
    created_at: '2026-12-27T00:00:00Z',
    updated_at: '2026-12-27T00:00:00Z',
  };
}

/** A series payload in 2b's documented shape (services.py's series_payload). */
export function series(id: number, overrides: Partial<Series> = {}): Record<string, unknown> {
  return {
    id,
    name: overrides.name ?? `Series ${id}`,
    target_language: overrides.target_language ?? 'es-MX',
    book_count: overrides.book_count ?? 1,
  };
}
