/**
 * T-1c-3 — CHAT-2 acceptance (UI) + G-3 (UI half) + PERF-1's cancellability
 * leg (decisions 3/4/5): mocked stream — deltas render in order into the
 * transient bubble; Stop keeps the partial labeled (`data-state="stopped"`)
 * and aborts the in-flight fetch; Regenerate replaces the answer; after two
 * regenerations "Version history (2)" lists both and fetches each by id; a
 * zero-delta `done` shows the empty-answer hint (never blank silence); a
 * stream truncated without a terminal surfaces the `network_error` banner
 * with the partial kept. Mocked streams use 0f's synthetic body-reader
 * pattern (streamTestUtils); the real-browser leg is V-1c-1.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import { chatSession, ev, msg, stubChatFetch } from './streamTestUtils';

const USER_ROW = msg(101, 1, 'user', 'hola');
const textbox = () => screen.getByRole('textbox', { name: /message/i });
// The shared queryClient + a prior cycle's in-flight refetch can leave the
// page in skeleton for a few microtasks after renderApp — wait it out.
const readyComposer = () => screen.findByRole('textbox', { name: /message/i });

beforeEach(() => {
  queryClient.clear();
});

describe('useSessionStream (page-level)', () => {
  it('test_stream_stop_regenerate_versions', async () => {
    const user = userEvent.setup();

    // -- Stop keeps the partial labeled + aborts in-flight (G-3 UI half) ----
    const stopStub = stubChatFetch({
      detail: (call) =>
        call === 0
          ? { body: chatSession([]) }
          : {
              body: chatSession([USER_ROW, msg(201, 2, 'assistant', 'par', { stopped: true })]),
            },
      streams: [
        { chunks: [ev('metadata', { model: 'm' }), ev('delta', { text: 'par' })] }, // hangs
      ],
    });
    let app = await renderApp('/chat/1');
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    await vi.waitFor(() => expect(screen.getByTestId('transcript').textContent).toContain('par'));
    await user.click(screen.getByTestId('stop-button'));
    const chip = await screen.findByTestId('stopped-chip');
    expect(chip).toHaveAttribute('data-state', 'stopped');
    expect(screen.getByTestId('transcript').textContent).toContain('par'); // partial kept
    expect(stopStub.readers[0].cancelCalls).toBeGreaterThan(0); // PERF-1: in-flight aborted
    await vi.waitFor(() => expect(screen.getAllByTestId('message')).toHaveLength(2)); // refetch lands
    app.unmount();

    // -- Regenerate replaces; two regenerations → versions viewable ---------
    queryClient.clear(); // the singleton client carries cycle 1's cache
    const detailFor = (call: number) => {
      if (call === 0) return chatSession([]);
      if (call === 1) return chatSession([USER_ROW, msg(201, 2, 'assistant', 'one')]);
      if (call === 2)
        return chatSession([USER_ROW, msg(202, 2, 'assistant', 'two', { versions: [201] })]);
      return chatSession([USER_ROW, msg(203, 2, 'assistant', 'three', { versions: [201, 202] })]);
    };
    const regenStub = stubChatFetch({
      detail: (call) => ({ body: detailFor(call) }),
      streams: [
        { chunks: [ev('delta', { text: 'one' }), ev('done', { finish: 'complete' })], hang: false },
        { chunks: [ev('delta', { text: 'two' }), ev('done', { finish: 'complete' })], hang: false },
        {
          chunks: [ev('delta', { text: 'three' }), ev('done', { finish: 'complete' })],
          hang: false,
        },
      ],
      byId: {
        '201': { body: { id: 201, created_at: '2026-12-27T00:00:01Z', text: 'one' } },
        '202': { body: { id: 202, created_at: '2026-12-27T00:00:02Z', text: 'two' } },
      },
    });
    app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    await vi.waitFor(() => expect(screen.getByTestId('transcript').textContent).toContain('one'));
    await vi.waitFor(() => expect(screen.getByTestId('regenerate-button')).toBeEnabled());
    await user.click(screen.getByTestId('regenerate-button')); // replaces the answer
    await vi.waitFor(() => expect(screen.getByTestId('transcript').textContent).toContain('two'));
    await vi.waitFor(() => expect(screen.getByTestId('regenerate-button')).toBeEnabled());
    await user.click(screen.getByTestId('regenerate-button'));
    await vi.waitFor(() => expect(screen.getByTestId('transcript').textContent).toContain('three'));
    await vi.waitFor(() => expect(screen.queryByText('one')).not.toBeInTheDocument()); // replaced

    const history = await screen.findByTestId('version-history');
    expect(history).toHaveTextContent('Version history (2)');
    await user.click(history);
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await vi.waitFor(() => expect(screen.getAllByTestId('version-entry')).toHaveLength(2));
    const entries = screen.getAllByTestId('version-entry');
    expect(entries[0]).toHaveTextContent('one'); // oldest-first
    expect(entries[1]).toHaveTextContent('two');
    expect(regenStub.byIdCalls()).toHaveLength(2); // each fetched by id
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    app.unmount();

    // -- Zero-delta done → the empty-answer hint, never blank silence -------
    queryClient.clear();
    stubChatFetch({
      detail: [
        { body: chatSession([]) },
        // The refetch after `done`: the server committed an empty assistant
        // row (1b T-1b-11's zero-delta done is valid) → the hint renders.
        { body: chatSession([msg(101, 1, 'user', 'hola'), msg(102, 2, 'assistant', '')]) },
      ],
      streams: [{ chunks: [ev('done', { finish: 'complete' })], hang: false }],
    });
    app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    expect(await screen.findByTestId('empty-answer')).toHaveTextContent(
      'The model returned no content.',
    );
    app.unmount();

    // -- Truncated without a terminal → network_error banner, partial kept ---
    queryClient.clear();
    stubChatFetch({
      detail: [{ body: chatSession([]) }],
      streams: [
        { chunks: [ev('metadata', { model: 'm' }), ev('delta', { text: 'par' })], hang: false },
      ],
    });
    app = await renderApp('/chat/1');
    await readyComposer();
    await user.type(textbox(), 'hola');
    await user.keyboard('{Enter}');
    const banner = await screen.findByTestId('error-banner');
    expect(banner).toHaveTextContent('The connection dropped before the reply finished.');
    expect(banner).toHaveTextContent('network_error');
    expect(screen.getByTestId('transcript').textContent).toContain('par'); // partial kept
    app.unmount();
  });
});
