/**
 * History page tests (slice 1e): T-1e-6 (HIST-1/HIST-3 UI, G-9 keyboard,
 * decision 2's PATCH + invalidate) and T-1e-7 (G-15 states, decision 10's
 * empty-`q` handling). The fetch stub routes the list/PATCH calls
 * (streamTestUtils, 1e's additive list config).
 *
 * Each renderApp cycle clears the shared queryClient first (singleton —
 * ChatPage.test's precedent). Real timers: the 300 ms search debounce fits
 * vi.waitFor's default window (ChatPage.test's precedent).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { chatSession, sessionSummary, stubChatFetch } from '../chat/streamTestUtils';
import { renderApp } from '../test-utils';

const ROWS = [
  sessionSummary(2, {
    title: 'Beta chat',
    pinned: true,
    tags: ['grammar'],
    message_count: 4,
    updated_at: '2026-12-26T00:00:00Z',
  }),
  sessionSummary(1, {
    title: 'Alpha chat',
    tags: ['verbs', 'travel'],
    message_count: 2,
    updated_at: '2026-12-20T00:00:00Z',
  }),
  sessionSummary(3, {
    title: '',
    mode: 'quiz',
    target_language: 'ko-KR',
    message_count: 0,
    updated_at: '2026-12-25T00:00:00Z',
  }),
];

let app: Awaited<ReturnType<typeof renderApp>> | undefined;

beforeEach(() => {
  queryClient.clear();
});

afterEach(() => {
  app?.unmount();
  app = undefined;
  vi.unstubAllGlobals();
});

describe('HistoryPage', () => {
  it('test_list_search_filter_and_row_actions', async () => {
    const user = userEvent.setup();
    const stub = stubChatFetch({
      list: [{ body: ROWS }],
      detail: [{ body: chatSession([]) }],
    });
    app = await renderApp('/history');

    // Rows render the list object's fields; the API's pinned-first order is
    // respected; an empty title renders the neutral placeholder.
    const rows = await screen.findAllByTestId(/^session-row-/);
    expect(rows.map((row) => row.getAttribute('data-testid'))).toEqual([
      'session-row-2',
      'session-row-1',
      'session-row-3',
    ]);
    const row1 = screen.getByTestId('session-row-1');
    expect(row1).toHaveTextContent('Alpha chat');
    expect(row1).toHaveTextContent('Chat'); // mode chip
    expect(row1).toHaveTextContent('es-MX'); // language
    expect(row1).toHaveTextContent('verbs');
    expect(row1).toHaveTextContent('travel');
    expect(row1).toHaveTextContent('2 turns');
    // Relative last activity ("now"/"X ago"/"last week" — Intl's auto form).
    expect(row1).toHaveTextContent(/now|ago|last|yesterday|today|tomorrow/);
    expect(screen.getByTestId('session-row-3')).toHaveTextContent('Untitled session');
    expect(screen.getByTestId('pinned-2')).toBeInTheDocument();
    expect(screen.queryByTestId('pinned-1')).toBeNull();

    // No delete/export control exists (5e owns them).
    expect(screen.queryByRole('button', { name: /delete/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /export/i })).toBeNull();

    // Debounced search: no query while typing, one per pause with `q`.
    const before = stub.listCalls().length;
    await user.type(screen.getByLabelText('Search sessions'), 'alpha');
    expect(stub.listCalls().length).toBe(before);
    await vi.waitFor(() => expect(stub.listCalls().length).toBe(before + 1));
    expect(stub.listCalls()[before][0]).toContain('q=alpha');

    // Filter selects query with params (AND with the debounced q).
    await user.click(screen.getByRole('combobox', { name: /mode/i }));
    await user.click(await screen.findByRole('option', { name: 'Quiz' }));
    await vi.waitFor(() => expect(stub.listCalls().length).toBe(before + 2));
    const filterUrl = stub.listCalls()[before + 1][0];
    expect(filterUrl).toContain('mode=quiz');
    expect(filterUrl).toContain('q=alpha');

    // Inline rename: Enter commits the PATCH; the list invalidation refetches.
    // (MUI puts data-testid on the root div — label queries hit the input.)
    await user.click(screen.getByTestId('rename-1'));
    await screen.findByTestId('rename-input');
    const renameInput = screen.getByLabelText('Title');
    await user.clear(renameInput);
    await user.type(renameInput, 'Gamma renamed');
    await user.keyboard('{Enter}');
    await vi.waitFor(() => expect(stub.patchCalls()).toHaveLength(1));
    expect(JSON.parse(String(stub.patchCalls()[0][1]?.body))).toEqual({ title: 'Gamma renamed' });
    await vi.waitFor(() => expect(stub.listCalls().length).toBe(before + 3));
    expect(app.router.state.location.pathname).toBe('/history'); // Enter did not navigate

    // Escape cancels the rename (no PATCH, input gone).
    await user.click(screen.getByTestId('rename-2'));
    const cancelInput = await screen.findByLabelText('Title');
    await user.clear(cancelInput);
    await user.type(cancelInput, 'Nope');
    await user.keyboard('{Escape}');
    expect(screen.queryByTestId('rename-input')).toBeNull();
    expect(stub.patchCalls()).toHaveLength(1);

    // Pin toggle PATCHes.
    await user.click(screen.getByTestId('pin-1'));
    await vi.waitFor(() => expect(stub.patchCalls()).toHaveLength(2));
    expect(JSON.parse(String(stub.patchCalls()[1][1]?.body))).toEqual({ pinned: true });

    // Tag editor: add + remove each commit the replaced list via one PATCH.
    await user.click(screen.getByTestId('tags-1'));
    const popover = await screen.findByTestId('tag-popover');
    expect(within(popover).getByTestId('tag-1-verbs')).toBeInTheDocument();
    await user.type(within(popover).getByLabelText('Add tag'), 'food');
    await user.click(within(popover).getByTestId('tag-add-1'));
    await vi.waitFor(() => expect(stub.patchCalls()).toHaveLength(3));
    expect(JSON.parse(String(stub.patchCalls()[2][1]?.body))).toEqual({
      tags: ['verbs', 'travel', 'food'],
    });
    await user.click(within(popover).getByTestId('remove-tag-1-verbs'));
    await vi.waitFor(() => expect(stub.patchCalls()).toHaveLength(4));
    expect(JSON.parse(String(stub.patchCalls()[3][1]?.body))).toEqual({ tags: ['travel'] });

    // Close the popover (Escape) — while open, its focus trap reverts focus
    // attempts on elements outside it. Wait for the trap's focus restore
    // (lands on the Tags button) before focusing the row, or the restore
    // steals focus back after the call.
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByTestId('tag-popover')).toBeNull());
    await vi.waitFor(() => expect(document.activeElement).toHaveAttribute('data-testid', 'tags-1'));

    // Keyboard pass: the row is focusable; Enter opens the session.
    const freshRow = screen.getByTestId('session-row-1');
    freshRow.focus();
    expect(document.activeElement).toBe(freshRow);
    fireEvent.keyDown(freshRow, { key: 'Enter' });
    await vi.waitFor(() => expect(app?.router.state.location.pathname).toBe('/chat/1'));

    app.unmount();
    app = undefined;

    // Clicking a row navigates to /chat/$id (fresh cycle — the previous one
    // ended on the chat page).
    queryClient.clear();
    stubChatFetch({ list: [{ body: ROWS }], detail: [{ body: chatSession([]) }] });
    app = await renderApp('/history');
    await user.click(await screen.findByTestId('session-row-2'));
    await vi.waitFor(() => expect(app?.router.state.location.pathname).toBe('/chat/2'));
  });

  it('test_empty_loading_error_and_no_results', async () => {
    const user = userEvent.setup();

    // Pending → skeleton (0d convention), not a blank page.
    stubChatFetch({ listPending: true });
    app = await renderApp('/history');
    expect(screen.getByTestId('history-skeleton')).toBeInTheDocument();
    expect(screen.queryByRole('listitem')).toBeNull();
    app.unmount();
    app = undefined;
    queryClient.clear();

    // Zero sessions → guidance EmptyState (not blank).
    stubChatFetch({ list: [{ body: [] }] });
    app = await renderApp('/history');
    expect(await screen.findByTestId('empty-state')).toHaveTextContent('No sessions yet');
    app.unmount();
    app = undefined;
    queryClient.clear();

    // Query error → banner (message + code) + retry; retry refetches.
    const errStub = stubChatFetch({
      list: [
        { status: 500, body: { error: { code: 'internal', message: 'Boom.', details: {} } } },
        { body: [sessionSummary(1, { title: 'Alpha chat' })] },
      ],
    });
    app = await renderApp('/history');
    const alert = await screen.findByTestId('history-error');
    expect(alert).toHaveTextContent('Boom.');
    expect(alert).toHaveTextContent('internal');
    await user.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByTestId('session-row-1')).toBeInTheDocument();
    expect(screen.queryByTestId('history-error')).toBeNull();
    expect(errStub.listCalls()).toHaveLength(2);
    app.unmount();
    app = undefined;
    queryClient.clear();

    // No matches → distinct no-results line + clear (not the zero-data state).
    stubChatFetch({
      list: (call) => ({ body: call === 1 ? [] : [sessionSummary(1, { title: 'Alpha chat' })] }),
    });
    app = await renderApp('/history');
    await screen.findByTestId('session-row-1');
    await user.type(screen.getByLabelText('Search sessions'), 'zzz');
    expect(await screen.findByTestId('no-results')).toHaveTextContent('No sessions match.');
    expect(screen.queryByTestId('empty-state')).toBeNull();
    await user.click(screen.getByTestId('clear-search'));
    expect(await screen.findByTestId('session-row-1')).toBeInTheDocument();
    expect(screen.queryByTestId('no-results')).toBeNull();
  });
});
