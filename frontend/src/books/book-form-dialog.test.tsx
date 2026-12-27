/**
 * Book form dialog tests (slice 2b): T-2b-11 — every field has an
 * accessible name (G-10); Escape closes without submitting (G-9);
 * submit POSTs/PATCHes the documented body; a 400's details.field renders
 * per field (decision 10); the language select is absent in edit mode
 * (decision 6); the series autocomplete suggests only same-language
 * series (decision 2's UI half).
 *
 * Rendered through the real page (renderApp) with the shared fetch stub;
 * each cycle clears the shared queryClient (HistoryPage.test precedent).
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

describe('BookFormDialog', () => {
  it('test_fields_validation_and_keyboard', async () => {
    const user = userEvent.setup();

    // -- create mode: accessible names, Escape, documented POST body ------
    const firstStub = stubBooksFetch({
      books: [{ body: [] }],
      series: [
        {
          body: [
            series(1, { name: 'En Marcha' }),
            series(2, { name: '한국어', target_language: 'ko-KR', book_count: 0 }),
          ],
        },
      ],
    });
    app = await renderApp('/books');
    await screen.findByTestId('add-book');
    await user.click(screen.getByTestId('add-book'));

    const dialog = await screen.findByRole('dialog');
    // Every field has an accessible name (G-10).
    expect(within(dialog).getByLabelText('Title')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Target language')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('CEFR level')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Series')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Position')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Description')).toBeInTheDocument();

    // Escape closes without submitting (G-9, 0d overlay convention).
    await user.type(within(dialog).getByLabelText('Title'), 'Draft');
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(firstStub.createCalls()).toHaveLength(0);

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- documented POST body (defaults: es-MX + A1) -----------------------
    const postStub = stubBooksFetch({
      books: [{ body: [] }],
      series: [{ body: [series(1, { name: 'En Marcha' })] }],
    });
    app = await renderApp('/books');
    await user.click(screen.getByTestId('add-book'));
    const createDialog = await screen.findByRole('dialog');
    await user.type(within(createDialog).getByLabelText('Title'), 'Gramática');
    await user.type(within(createDialog).getByLabelText('Series'), 'En Marcha');
    await user.type(within(createDialog).getByLabelText('Position'), '2');
    await user.click(within(createDialog).getByTestId('save-book'));
    await vi.waitFor(() => expect(postStub.createCalls()).toHaveLength(1));
    const [createUrl, createInit] = postStub.createCalls()[0];
    // API_BASE prefixes the path in dev/test (0d's client); the route is
    // what matters here.
    expect(createUrl).toContain('/api/books');
    expect(JSON.parse(String(createInit?.body))).toEqual({
      title: 'Gramática',
      target_language: 'es-MX',
      cefr_level: 'A1',
      series_name: 'En Marcha',
      series_position: 2,
      description: '',
    });

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- 400 details.field renders per field; dialog stays open ------------
    stubBooksFetch({
      books: [{ body: [] }],
      series: [{ body: [] }],
      create: [
        {
          status: 400,
          body: {
            error: {
              code: 'validation',
              message: 'The request failed validation.',
              details: { field: 'title' },
            },
          },
        },
      ],
    });
    app = await renderApp('/books');
    await user.click(screen.getByTestId('add-book'));
    const errDialog = await screen.findByRole('dialog');
    await user.click(within(errDialog).getByTestId('save-book'));
    expect(await within(errDialog).findByText(/Enter a title/)).toBeInTheDocument();
    // The dialog kept its inputs open (failed create renders inline).
    expect(screen.queryByRole('dialog')).toBeInTheDocument();

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- edit mode: language select absent (decision 6); PATCH body --------
    const editStub = stubBooksFetch({
      books: [
        {
          body: [
            book(1, {
              title: 'Gramática',
              series_id: 1,
              series_name: 'En Marcha',
              series_position: 1,
              cefr_level: 'A1',
            }),
          ],
        },
      ],
      series: [{ body: [series(1, { name: 'En Marcha' })] }],
    });
    app = await renderApp('/books');
    await screen.findByTestId('book-card-1');
    await user.click(screen.getByTestId('edit-book-1'));
    const editDialog = await screen.findByRole('dialog');
    // Pre-filled from the book.
    expect(within(editDialog).getByLabelText('Title')).toHaveValue('Gramática');
    // The language select is create-only (decision 6).
    expect(within(editDialog).queryByLabelText('Target language')).toBeNull();
    await user.click(within(editDialog).getByTestId('save-book'));
    await vi.waitFor(() => expect(editStub.patchCalls()).toHaveLength(1));
    const [patchUrl, patchInit] = editStub.patchCalls()[0];
    expect(patchUrl).toContain('/api/books/1');
    const patchBody = JSON.parse(String(patchInit?.body));
    expect(patchBody).toEqual({
      title: 'Gramática',
      cefr_level: 'A1',
      description: '',
      series_name: 'En Marcha',
      series_position: 1,
    });
    expect(patchBody.target_language).toBeUndefined();

    app.unmount();
    app = undefined;
    queryClient.clear();

    // -- series autocomplete: same-language suggestions only --------------
    stubBooksFetch({
      books: [{ body: [] }],
      series: [
        {
          body: [
            series(1, { name: 'En Marcha' }),
            series(2, { name: '한국어', target_language: 'ko-KR', book_count: 0 }),
          ],
        },
      ],
    });
    app = await renderApp('/books');
    await user.click(screen.getByTestId('add-book'));
    const acDialog = await screen.findByRole('dialog');
    // Default language es-MX: only the es-MX series is suggested.
    await user.click(within(acDialog).getByLabelText('Series'));
    expect(await screen.findByRole('option', { name: 'En Marcha' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: '한국어' })).toBeNull();

    // Switching the language re-scopes the suggestions (decision 2).
    await user.keyboard('{Escape}'); // close the listbox, not the dialog
    await user.click(within(acDialog).getByRole('combobox', { name: /target language/i }));
    await user.click(await screen.findByRole('option', { name: 'Korean' }));
    await user.click(within(acDialog).getByLabelText('Series'));
    expect(await screen.findByRole('option', { name: '한국어' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'En Marcha' })).toBeNull();
  });
});
