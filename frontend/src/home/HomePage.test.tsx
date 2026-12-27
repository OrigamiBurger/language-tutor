/**
 * Home page tests (slice 1e): T-1e-9 (decision 8; HIST-2 entry point) —
 * the Recent sessions card shows the top 5 by updated_at (NOT the API's
 * pinned-first order), rows navigate to /chat/$id, zero sessions → one
 * guidance line, and no stats/streak/due-card elements (3f/5c/3d own those;
 * the guidance copy may name them, the elements must not exist).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { chatSession, sessionSummary, stubChatFetch } from '../chat/streamTestUtils';
import { renderApp } from '../test-utils';

const SUMMARIES = [
  // The API's order is pinned-first; the card re-sorts by updated_at.
  sessionSummary(1, { title: 'Pinned old', pinned: true, updated_at: '2026-12-20T00:00:00Z' }),
  sessionSummary(2, { title: 'Fresh', updated_at: '2026-12-27T00:00:00Z' }),
  sessionSummary(3, { title: 'Second', updated_at: '2026-12-26T00:00:00Z' }),
  sessionSummary(4, { title: 'Third', updated_at: '2026-12-25T00:00:00Z' }),
  sessionSummary(5, { title: 'Fourth', updated_at: '2026-12-24T00:00:00Z' }),
  sessionSummary(6, { title: 'Fifth', updated_at: '2026-12-23T00:00:00Z' }),
  sessionSummary(7, { title: 'Sixth', updated_at: '2026-12-22T00:00:00Z' }),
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

describe('HomePage', () => {
  it('test_recent_sessions_card', async () => {
    const user = userEvent.setup();
    stubChatFetch({ list: [{ body: SUMMARIES }], detail: [{ body: chatSession([]) }] });
    app = await renderApp('/');

    // Top 5 by updated_at, time-ordered — the pinned-first API order is NOT
    // the card's order, and the 6th/7th rows are absent.
    const rows = await screen.findAllByTestId(/^recent-row-/);
    expect(rows).toHaveLength(5);
    const texts = rows.map((row) => row.textContent ?? '');
    expect(texts[0]).toContain('Fresh');
    expect(texts[1]).toContain('Second');
    expect(texts[2]).toContain('Third');
    expect(texts[3]).toContain('Fourth');
    expect(texts[4]).toContain('Fifth');
    expect(screen.queryByText(/Pinned old/)).toBeNull();
    expect(screen.queryByText(/Sixth/)).toBeNull();

    // Rows navigate to /chat/$id.
    await user.click(rows[0]);
    await vi.waitFor(() => expect(app?.router.state.location.pathname).toBe('/chat/2'));

    app.unmount();
    app = undefined;
    queryClient.clear();

    // Zero sessions → one guidance line (not blank).
    stubChatFetch({ list: [{ body: [] }] });
    app = await renderApp('/');
    expect(await screen.findByTestId('recent-empty')).toBeInTheDocument();

    // No stats/streak/due-card elements (3f/5c/3d own those).
    expect(screen.queryByTestId('streak-card')).toBeNull();
    expect(screen.queryByTestId('due-cards')).toBeNull();
    expect(screen.queryByRole('heading', { name: /streak/i })).toBeNull();
    expect(screen.queryByRole('heading', { name: /due/i })).toBeNull();
  });
});
