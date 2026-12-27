/**
 * Chat page tests (slice 1c): T-1c-2 (G-5; decisions 6/10/11), T-1c-7
 * (G-6/G-8; decisions 3/14), T-1c-8 (G-8/REL-2/G-15; decision 13), T-1c-9
 * (G-9; 1c exit check; decision 17), T-1c-10 (G-10/A11Y-4; 0f decision 12),
 * T-1c-11 (G-15; decisions 12/13). Mocked streams use 0f's synthetic
 * body-reader pattern (streamTestUtils); the real-browser leg is V-1c-1.
 *
 * Each renderApp cycle clears the shared queryClient first — the client is
 * a singleton (test-utils), so consecutive `/chat/1` renders would otherwise
 * hit the previous cycle's cache (stale data / missed skeleton).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { NETWORK_ERROR_MESSAGE } from '../api/client';
import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import { chatSession, ev, msg, stubChatFetch } from './streamTestUtils';

const COMPOSER = { name: /message/i } as const;
const textbox = () => screen.getByRole('textbox', COMPOSER);
const readyComposer = () => screen.findByRole('textbox', COMPOSER);
const button = (name: string) => screen.getByRole('button', { name });

function following(a: Element, b: Element): void {
  // G-9's Tab order, judged as relative DOM order (decision 17's list ends
  // with per-message actions, which render inside the transcript above the
  // composer — the recorded deviation; the layout is decision 12's).
  expect(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
}

beforeEach(() => {
  queryClient.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('ChatSessionPage', () => {
  it('test_stance_banner_and_depth_control', async () => {
    const user = userEvent.setup();

    // The banner shows iff `learning_stance` (decision 10 — read-only here).
    stubChatFetch({ detail: [{ body: chatSession([], { learning_stance: true }) }] });
    let app = await renderApp('/chat/1');
    expect(await screen.findByTestId('stance-chip')).toHaveTextContent('Learning session');
    app.unmount();

    queryClient.clear();
    stubChatFetch({ detail: [{ body: chatSession([], { learning_stance: false }) }] });
    app = await renderApp('/chat/1');
    await screen.findByTestId('chat-page');
    expect(screen.queryByTestId('stance-chip')).not.toBeInTheDocument();
    app.unmount();

    // The sheet's per-session override sends the flag at create (decision 11).
    queryClient.clear();
    const sheetStub = stubChatFetch({
      create: { status: 201, body: { id: 42 } },
      detail: [{ body: chatSession([]) }],
    });
    app = await renderApp('/');
    await user.click(screen.getByTestId('ask-question'));
    await user.click(await screen.findByRole('switch', { name: /learning session/i }));
    await user.click(screen.getByTestId('create-button'));
    await vi.waitFor(() => expect(sheetStub.createCalls()).toHaveLength(1));
    expect(JSON.parse(String(sheetStub.createCalls()[0][1]?.body))).toMatchObject({
      learning_stance: false,
    });
    app.unmount();

    // The depth select PATCHes and the new value renders (decisions 6/16).
    queryClient.clear();
    const depthStub = stubChatFetch({
      detail: [
        { body: chatSession([], { depth: 'standard' }) },
        { body: chatSession([], { depth: 'deep' }) }, // the refetch after the PATCH
      ],
      patch: [{ body: chatSession([], { depth: 'deep' }) }],
    });
    app = await renderApp('/chat/1');
    await screen.findByTestId('chat-page');
    await user.click(screen.getByRole('combobox', { name: /depth/i }));
    await user.click(await screen.findByRole('option', { name: 'Deep' }));
    await vi.waitFor(() => expect(depthStub.patchCalls()).toHaveLength(1));
    expect(JSON.parse(String(depthStub.patchCalls()[0][1]?.body))).toEqual({ depth: 'deep' });
    await vi.waitFor(() =>
      expect(screen.getByRole('combobox', { name: /depth/i })).toHaveTextContent('Deep'),
    );
    app.unmount();

    // Invalid depth → the 400 surfaces as a banner (the select can't produce
    // an invalid value; the server-rejection path is what the UI owns).
    queryClient.clear();
    stubChatFetch({
      detail: [{ body: chatSession([], { depth: 'standard' }) }],
      patch: [
        {
          status: 400,
          body: {
            error: {
              code: 'validation',
              message: 'The request failed validation.',
              details: { field: 'depth' },
            },
          },
        },
      ],
    });
    app = await renderApp('/chat/1');
    await screen.findByTestId('chat-page');
    await user.click(screen.getByRole('combobox', { name: /depth/i }));
    await user.click(await screen.findByRole('option', { name: 'Deep' }));
    expect(await screen.findByTestId('error-banner')).toHaveTextContent('validation');
    app.unmount();
  });

  it('test_draft_preserved_and_reload_recovery', async () => {
    const user = userEvent.setup();

    // A stream `error` event keeps the composer draft and shows the banner
    // (G-6/G-8 — the sent text comes back; decision 13).
    stubChatFetch({
      detail: [{ body: chatSession([]) }],
      streams: [
        {
          chunks: [
            ev('metadata', { model: 'm' }),
            ev('delta', { text: 'par' }),
            ev('error', {
              code: 'model_unreachable',
              message: 'Could not reach the model endpoint.',
              details: {},
            }),
          ],
          hang: false,
        },
      ],
    });
    let app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    expect(await screen.findByTestId('error-banner')).toHaveTextContent('model_unreachable');
    expect(textbox()).toHaveValue('hola'); // draft restored
    app.unmount();

    // Unmount mid-stream aborts the fetch (decision 14; PERF cancellability).
    queryClient.clear();
    const abortStub = stubChatFetch({
      detail: [{ body: chatSession([]) }],
      streams: [{ chunks: [ev('metadata', { model: 'm' }), ev('delta', { text: 'x' })] }], // hangs
    });
    app = await renderApp('/chat/1');
    await readyComposer(); // the cleared cache + a prior cycle's in-flight refetch settle first
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    await vi.waitFor(() => expect(abortStub.streamCalls()).toHaveLength(1));
    app.unmount();
    // The abort's reader-cancel lands in a microtask after unmount — wait it.
    await vi.waitFor(() => expect(abortStub.readers[0].cancelCalls).toBeGreaterThan(0));
    expect(abortStub.streamCalls()[0][1]?.signal?.aborted).toBe(true);

    // A reload of a transcript ending at a user message offers Regenerate
    // (1b decision 3's user-last → retry; 0f decision 4's settled loss).
    queryClient.clear();
    const reloadStub = stubChatFetch({
      detail: [
        { body: chatSession([msg(101, 1, 'user', 'hola')]) },
        {
          body: chatSession([msg(101, 1, 'user', 'hola'), msg(102, 2, 'assistant', 'nuevo')]),
        },
      ],
      streams: [
        {
          chunks: [ev('delta', { text: 'nuevo' }), ev('done', { finish: 'complete' })],
          hang: false,
        },
      ],
    });
    app = await renderApp('/chat/1');
    const regenerate = await screen.findByTestId('regenerate-button');
    expect(regenerate).toBeEnabled();
    await user.click(regenerate);
    await vi.waitFor(() => expect(reloadStub.streamCalls()).toHaveLength(1));
    expect(reloadStub.streamCalls()[0][0]).toMatch(/regenerate$/);
    await vi.waitFor(() => expect(screen.getByTestId('transcript').textContent).toContain('nuevo'));
    app.unmount();
  });

  it('test_error_banners_and_retry', async () => {
    const user = userEvent.setup();

    // model_unreachable error event → banner with message + code; Regenerate
    // re-issues the request (G-8's path).
    const unreachable = stubChatFetch({
      detail: [
        { body: chatSession([]) },
        { body: chatSession([msg(101, 1, 'user', 'hola')]) }, // the refetch after the error
      ],
      streams: [
        {
          chunks: [
            ev('metadata', { model: 'm' }),
            ev('delta', { text: 'par' }),
            ev('error', {
              code: 'model_unreachable',
              message: 'Could not reach the model endpoint.',
              details: {},
            }),
          ],
          hang: false,
        },
        {
          chunks: [ev('delta', { text: 'nuevo' }), ev('done', { finish: 'complete' })],
          hang: false,
        },
      ],
    });
    let app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    const banner = await screen.findByTestId('error-banner');
    expect(banner).toHaveTextContent('Could not reach the model endpoint.');
    expect(banner).toHaveTextContent('model_unreachable');
    await user.click(await screen.findByTestId('regenerate-button'));
    await vi.waitFor(() => expect(unreachable.streamCalls()).toHaveLength(2));
    expect(unreachable.streamCalls()[1][0]).toMatch(/regenerate$/);
    await vi.waitFor(() => expect(screen.queryByTestId('error-banner')).not.toBeInTheDocument());
    app.unmount();

    // 409 model_not_configured → banner + the /settings fix path (0e).
    queryClient.clear();
    stubChatFetch({
      detail: [{ body: chatSession([]) }],
      streams: [
        {
          http: 409,
          envelope: {
            error: {
              code: 'model_not_configured',
              message: 'Model settings are incomplete.',
              details: {},
            },
          },
        },
      ],
    });
    app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    expect(await screen.findByTestId('error-banner')).toHaveTextContent(
      'Model settings are incomplete.',
    );
    expect(screen.getByRole('link', { name: /configure the model/i })).toHaveAttribute(
      'href',
      expect.stringContaining('/settings'),
    );
    app.unmount();

    // 409 conflict → the specific in-flight copy; composer re-enabled.
    queryClient.clear();
    stubChatFetch({
      detail: [{ body: chatSession([]) }],
      streams: [
        {
          http: 409,
          envelope: { error: { code: 'conflict', message: 'State conflict.', details: {} } },
        },
      ],
    });
    app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    expect(await screen.findByTestId('error-banner')).toHaveTextContent(
      'A reply is already streaming in this session',
    );
    expect(textbox()).toBeEnabled();
    app.unmount();

    // Backend down → the fetch rejects → 0d's user-safe network_error message.
    queryClient.clear();
    stubChatFetch({
      detail: [{ body: chatSession([]) }],
      streams: [{ reject: true }],
    });
    app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    expect(await screen.findByTestId('error-banner')).toHaveTextContent(NETWORK_ERROR_MESSAGE);
    expect(screen.getByTestId('error-banner')).toHaveTextContent('network_error');
    app.unmount();
  });

  it('test_keyboard_only_send_stop_and_overlays', async () => {
    const user = userEvent.setup();

    // Tab order (relative DOM order): depth → chips → composer → Send →
    // Stop. A full send→stop cycle completes without pointer events.
    const kbStub = stubChatFetch({
      detail: [
        { body: chatSession([]) },
        {
          body: chatSession([
            msg(101, 1, 'user', 'hola'),
            msg(102, 2, 'assistant', 'x', { stopped: true }),
          ]),
        },
      ],
      streams: [{ chunks: [ev('metadata', { model: 'm' }), ev('delta', { text: 'x' })] }], // hangs
    });
    let app = await renderApp('/chat/1');
    await screen.findByTestId('chat-page');
    following(
      screen.getByRole('combobox', { name: /depth/i }),
      screen.getByTestId('suggested-chips'),
    );
    following(screen.getByTestId('suggested-chips'), screen.getByTestId('composer'));
    following(screen.getByTestId('composer'), screen.getByTestId('send-button'));
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}'); // Enter sends from the textarea
    const stop = await screen.findByTestId('stop-button');
    following(screen.getByTestId('send-button'), stop);
    stop.focus();
    await user.keyboard('{Enter}'); // keyboard-only stop
    await vi.waitFor(() => expect(screen.getByTestId('stopped-chip')).toBeInTheDocument());

    // Escape closes the long-paste confirm dialog (nothing sent without it).
    fireEvent.change(textbox(), { target: { value: 'x'.repeat(2001) } });
    expect(screen.getByTestId('paste-warning')).toBeInTheDocument();
    fireEvent.keyDown(textbox(), { key: 'Enter' });
    expect(await screen.findByTestId('send-confirm-text')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await vi.waitFor(() =>
      expect(screen.queryByTestId('send-confirm-text')).not.toBeInTheDocument(),
    );
    expect(kbStub.streamCalls()).toHaveLength(1); // the confirm gated the send

    // Escape closes the version dialog.
    app.unmount();
    queryClient.clear();
    stubChatFetch({
      detail: [
        {
          body: chatSession([
            msg(101, 1, 'user', 'hola'),
            msg(102, 2, 'assistant', 'answer', { versions: [900] }),
          ]),
        },
      ],
    });
    app = await renderApp('/chat/1');
    await user.click(await screen.findByTestId('version-history'));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    app.unmount();

    // Escape closes the new-session sheet without creating (T-1c-1's leg,
    // re-proved here per the test's "sheet/confirm/version" wording).
    queryClient.clear();
    const sheetStub = stubChatFetch({ create: { status: 201, body: { id: 42 } } });
    app = await renderApp('/');
    await user.click(screen.getByTestId('ask-question'));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(sheetStub.createCalls()).toHaveLength(0);
    app.unmount();
  });

  it('test_live_region_coalescing', async () => {
    const full = Array.from({ length: 50 }, (_, i) => `t${i} `).join('');
    stubChatFetch({
      detail: [
        { body: chatSession([]) },
        {
          body: chatSession([
            msg(101, 1, 'user', 'hola'),
            msg(102, 2, 'assistant', full, { stopped: true }),
          ]),
        },
      ],
      streams: [
        {
          chunks: [
            ev('metadata', { model: 'm' }),
            ...Array.from({ length: 50 }, (_, i) => ev('delta', { text: `t${i} ` })),
          ],
        },
      ],
    });
    await renderApp('/chat/1');
    await screen.findByTestId('chat-page');
    // Freeze time after mount (the status chip's 30 s poll must not fire).
    vi.useFakeTimers();
    const composer = textbox();
    fireEvent.change(composer, { target: { value: 'hola' } });
    await act(async () => {
      fireEvent.keyDown(composer, { key: 'Enter' });
    });
    // The visible transcript renders every delta immediately (G-3/PERF-2)…
    // (markdown trims the trailing space — compare against trimEnd()).
    expect(screen.getByTestId('transcript').textContent).toContain(full.trimEnd());
    // …while the live region announced at most the first snapshot (decision 12).
    const live = screen.getByTestId('transcript-live');
    expect(live).toHaveAttribute('aria-live', 'polite');
    expect(live.textContent).toBe('t0 ');
    // Terminal flush: Stop → the live region flushes exactly once, then stays.
    await act(async () => {
      fireEvent.click(screen.getByTestId('stop-button'));
    });
    expect(live.textContent).toBe(full);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(live.textContent).toBe(full); // no timer-driven updates

    // Every control has an accessible name (G-10).
    for (const el of screen.getAllByRole('button')) {
      const name = el.textContent?.trim() || el.getAttribute('aria-label') || '';
      expect(name).not.toBe('');
    }
    expect(screen.getByLabelText('Depth')).toBeInTheDocument();
    expect(textbox()).toBeInTheDocument();
  });

  it('test_empty_loading_states', async () => {
    const user = userEvent.setup();

    // Zero messages → guidance empty state, never a blank page (decision 12).
    stubChatFetch({ detail: [{ body: chatSession([]) }] });
    let app = await renderApp('/chat/1');
    expect(await screen.findByTestId('empty-state')).toHaveTextContent('No messages yet');
    app.unmount();

    // Detail query pending → skeleton (0d's pending convention).
    queryClient.clear();
    stubChatFetch({ detailPending: true });
    app = await renderApp('/chat/1');
    expect(await screen.findByTestId('detail-skeleton')).toBeInTheDocument();
    app.unmount();

    // Detail query error → banner + retry (decision 13).
    queryClient.clear();
    stubChatFetch({
      detail: (call) =>
        call === 0
          ? {
              status: 500,
              body: { error: { code: 'internal', message: 'Internal error.', details: {} } },
            }
          : { body: chatSession([]) },
    });
    app = await renderApp('/chat/1');
    expect(await screen.findByTestId('detail-error')).toHaveTextContent('Internal error.');
    await user.click(button('Retry'));
    await vi.waitFor(() => expect(screen.queryByTestId('detail-error')).not.toBeInTheDocument());
    expect(screen.getByTestId('empty-state')).toHaveTextContent('No messages yet');
    app.unmount();

    // Detail 404 → guidance + History link (anomalous until 5e's delete).
    queryClient.clear();
    stubChatFetch({
      detail: [
        { status: 404, body: { error: { code: 'not_found', message: 'Not found.', details: {} } } },
      ],
    });
    app = await renderApp('/chat/1');
    expect(await screen.findByTestId('empty-state')).toHaveTextContent('Session not found');
    expect(screen.getByRole('link', { name: /go to history/i })).toHaveAttribute(
      'href',
      expect.stringContaining('/history'),
    );
    app.unmount();
  });
});
