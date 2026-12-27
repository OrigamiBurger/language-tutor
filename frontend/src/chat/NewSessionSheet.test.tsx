/**
 * T-1c-1 — CHAT-1 entry + G-15 sheet leg (decisions 1/11): Home's "Ask a
 * question" opens the sheet; create POSTs {mode, tags, depth,
 * learning_stance} and navigates to /chat/$id; tag bounds validated
 * client-side (mirrors 1b decision 11); Escape closes without creating; a
 * failed create renders an inline field-level message and keeps the sheet
 * open with its inputs intact.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import { chatSession, stubChatFetch } from './streamTestUtils';

const CREATED = { id: 42, mode: 'chat', title: '', tags: [], depth: 'standard' };

describe('NewSessionSheet', () => {
  beforeEach(() => {
    queryClient.clear();
  });

  it('test_sheet_creates_session_and_navigates', async () => {
    const user = userEvent.setup();

    // Escape closes without creating (0d convention).
    const escStub = stubChatFetch({ create: { status: 201, body: CREATED } });
    let app = await renderApp('/');
    await user.click(screen.getByTestId('ask-question'));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(escStub.createCalls()).toHaveLength(0);
    app.unmount();

    // Failed create → inline field-level message; sheet stays open with its
    // inputs intact.
    stubChatFetch({
      create: {
        status: 400,
        body: {
          error: { code: 'validation', message: 'The request failed validation.', details: {} },
        },
      },
    });
    app = await renderApp('/');
    await user.click(screen.getByTestId('ask-question'));
    await user.type(screen.getByLabelText('Topic tag'), 'verbs');
    await user.click(screen.getByRole('button', { name: 'Add tag' }));
    await user.click(screen.getByTestId('create-button'));
    expect(await screen.findByTestId('create-error')).toHaveTextContent('validation');
    expect(screen.getByRole('dialog')).toBeInTheDocument(); // stays open
    expect(screen.getByText('verbs')).toBeInTheDocument(); // the added tag persists (chip)
    app.unmount();

    // Tag bounds validated client-side (1b decision 11 mirror).
    stubChatFetch({ create: { status: 201, body: CREATED } });
    app = await renderApp('/');
    await user.click(screen.getByTestId('ask-question'));
    fireEvent.change(screen.getByLabelText('Topic tag'), { target: { value: 'x'.repeat(81) } });
    await user.click(screen.getByRole('button', { name: 'Add tag' }));
    expect(await screen.findByTestId('tag-error')).toBeInTheDocument();
    expect(screen.queryByText('x'.repeat(81))).not.toBeInTheDocument();
    app.unmount();

    // Happy path: create POSTs the documented body and navigates to /chat/$id.
    const happy = stubChatFetch({
      create: { status: 201, body: CREATED },
      detail: [{ body: chatSession([]) }],
    });
    app = await renderApp('/');
    await user.click(screen.getByTestId('ask-question'));
    await user.type(screen.getByLabelText('Topic tag'), 'verbs');
    await user.click(screen.getByRole('button', { name: 'Add tag' }));
    await user.click(screen.getByRole('combobox', { name: /depth/i }));
    await user.click(await screen.findByRole('option', { name: 'Deep' }));
    await user.click(await screen.findByRole('switch', { name: /learning session/i }));
    await user.click(screen.getByTestId('create-button'));
    await vi.waitFor(() => expect(happy.createCalls()).toHaveLength(1));
    const [, init] = happy.createCalls()[0];
    expect(JSON.parse(String(init?.body))).toEqual({
      mode: 'chat',
      tags: ['verbs'],
      depth: 'deep',
      learning_stance: false,
    });
    await vi.waitFor(() => expect(app.router.state.location.pathname).toBe('/chat/42'));
    expect(await screen.findByTestId('chat-page')).toBeInTheDocument();
  });
});
