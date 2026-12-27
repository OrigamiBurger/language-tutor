/**
 * Book library screen tests (slice 2b): T-2b-10 (grouping, one-click
 * series switching, search, G-15 empty/loading/error states) and T-2b-12
 * (delete confirmation: copy, focus on Cancel, zero-DELETE cancel,
 * confirm → DELETE + list/series invalidation).
 *
 * Each renderApp cycle clears the shared queryClient first and the fetch
 * stub is unstubbed after (HistoryPage.test's precedent).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import { book, series, stubBooksFetch } from './booksTestUtils';

let app: Awaited<ReturnType<typeof renderApp>> | undefined;

beforeEach(() => {
  queryClient.clear();
});

afterEach(() => {
  app?.unmount();
  app = undefined;
  vi.unstubAllGlobals();
});

describe('BookLibraryPage', () => {
  it('test_groups_filters_search_and_states', async () => {
    const user = userEvent.setup();

    // -- grouping + card fields + one-click series switching --------------
    stubBooksFetch({
      books: [
        {
          body: [
            book(1, {
              title: 'Gramática',
              series_id: 1,
              series_name: 'En Marcha',
              series_position: 1,
              cefr_level: 'A2',
            }),
            book(2, {
              title: 'Cuentos',
              series_id: 1,
              series_name: 'En Marcha',
              series_position: 2,
              cefr_level: 'A1',
            }),
            book(3, {
              title: '안녕',
              series_id: 2,
              series_name: '한국어',
              series_position: 1,
              target_language: 'ko-KR',
              cefr_level: 'B1',
            }),
          ],
        },
      ],
      series: [
        {
          body: [
            series(1, { name: 'En Marcha', book_count: 2 }),
            series(2, { name: '한국어', book_count: 1, target_language: 'ko-KR' }),
          ],
        },
      ],
    });
    app = await renderApp('/books');
    await screen.findAllByTestId(/^book-card-/);

    // Grouped under series headings (decision 8's client-side grouping).
    const group1 = screen.getByTestId('series-group-1');
    expect(within(group1).getByTestId('book-card-1')).toBeInTheDocument();
    expect(within(group1).getByTestId('book-card-2')).toBeInTheDocument();
    expect(
      within(screen.getByTestId('series-group-2')).getByTestId('book-card-3'),
    ).toBeInTheDocument();

    // Card fields: title, «series» · book N, language + CEFR chips, and
    // decision 7's honest placeholders ("0 pages", "—").
    const card1 = screen.getByTestId('book-card-1');
    expect(card1).toHaveTextContent('Gramática');
    expect(card1).toHaveTextContent('«En Marcha» · book 1');
    expect(card1).toHaveTextContent('es-MX');
    expect(card1).toHaveTextContent('A2');
    expect(card1).toHaveTextContent('0 pages');
    expect(card1).toHaveTextContent('Last used: —');

    // Search field present (the toolbar's search box).
    expect(screen.getByLabelText('Search books')).toBeInTheDocument();

    // One-click series switching (BOOK-1): a chip filters to that series.
    await user.click(screen.getByTestId('series-chip-2'));
    expect(screen.queryByTestId('book-card-1')).toBeNull();
    expect(screen.getByTestId('book-card-3')).toBeInTheDocument();
    expect(screen.getByTestId('series-chip-2')).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByTestId('series-chip-all'));
    expect(screen.getByTestId('book-card-1')).toBeInTheDocument();

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- no matches → guidance + Clear filters; clear restores ------------
    stubBooksFetch({
      books: (call) => (call === 0 ? { body: [book(1, { title: 'Gramática' })] } : { body: [] }),
      series: [{ body: [series(1, { name: 'En Marcha' })] }],
    });
    app = await renderApp('/books');
    await screen.findByTestId('book-card-1');
    await user.type(screen.getByLabelText('Search books'), 'zzz');
    expect(await screen.findByTestId('no-matches')).toHaveTextContent('No books match.');
    expect(screen.queryByTestId('empty-state')).toBeNull();
    await user.click(screen.getByTestId('clear-filters'));
    expect(await screen.findByTestId('book-card-1')).toBeInTheDocument();
    expect(screen.queryByTestId('no-matches')).toBeNull();

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- API error → message + code + Retry (G-8); retry recovers ---------
    const errStub = stubBooksFetch({
      books: [
        { status: 500, body: { error: { code: 'internal', message: 'Boom.', details: {} } } },
        { body: [book(1, { title: 'Gramática' })] },
      ],
      series: [{ body: [] }],
    });
    app = await renderApp('/books');
    const alert = await screen.findByTestId('books-error');
    expect(alert).toHaveTextContent('Boom.');
    expect(alert).toHaveTextContent('internal');
    await user.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByTestId('book-card-1')).toBeInTheDocument();
    expect(screen.queryByTestId('books-error')).toBeNull();
    expect(errStub.booksCalls()).toHaveLength(2);

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- empty library → guidance EmptyState + Add action (G-15) ----------
    stubBooksFetch({ books: [{ body: [] }], series: [{ body: [] }] });
    app = await renderApp('/books');
    expect(await screen.findByTestId('empty-state')).toHaveTextContent('No books yet');
    expect(screen.getByTestId('add-book-empty')).toBeInTheDocument();

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- loading → skeleton, not a blank page ------------------------------
    stubBooksFetch({ booksPending: true, series: [{ body: [] }] });
    app = await renderApp('/books');
    expect(screen.getByTestId('books-skeleton')).toBeInTheDocument();
  });

  it('test_delete_confirm_states_removal', async () => {
    const user = userEvent.setup();
    const stub = stubBooksFetch({
      books: [
        {
          body: [
            book(1, { title: 'Gramática', series_id: 1, series_name: 'En Marcha' }),
            book(2, {
              title: 'Cuentos',
              series_id: 1,
              series_name: 'En Marcha',
              series_position: 2,
            }),
          ],
        },
      ],
      series: [{ body: [series(1, { name: 'En Marcha', book_count: 2 })] }],
      del: [{ status: 204 }],
    });
    app = await renderApp('/books');
    await screen.findByTestId('book-card-1');

    // Delete opens the confirmation stating exactly what is removed (§5).
    await user.click(screen.getByTestId('delete-book-1'));
    expect(await screen.findByTestId('delete-confirm-text')).toHaveTextContent(
      'Delete «Gramática»? This removes the book and its metadata. The series stays in your library.',
    );

    // Focus starts on Cancel (G-9).
    await vi.waitFor(() =>
      expect(document.activeElement).toHaveAttribute('data-testid', 'delete-cancel'),
    );

    // Cancel issues zero DELETEs and closes the dialog.
    await user.click(screen.getByTestId('delete-cancel'));
    await vi.waitFor(() => expect(screen.queryByTestId('delete-confirm-text')).toBeNull());
    expect(stub.deleteCalls()).toHaveLength(0);

    // Reopen + confirm → DELETE to the book; list + series queries
    // invalidate (refetch — counts and chips change with the write).
    await user.click(screen.getByTestId('delete-book-1'));
    await screen.findByTestId('delete-confirm-text');
    await user.click(screen.getByTestId('delete-confirm'));
    await vi.waitFor(() => expect(stub.deleteCalls()).toHaveLength(1));
    expect(stub.deleteCalls()[0][0]).toContain('/api/books/1');
    await vi.waitFor(() => expect(stub.booksCalls().length).toBeGreaterThan(1));
    expect(stub.seriesCalls().length).toBeGreaterThan(0);
    // The dialog closed after confirming.
    await vi.waitFor(() => expect(screen.queryByTestId('delete-confirm-text')).toBeNull());
  });
});
