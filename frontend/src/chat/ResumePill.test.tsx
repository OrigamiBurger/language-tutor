/**
 * Resume pill tests (slice 1e): T-1e-8 (HIST-2 acceptance, decision 5) —
 * scroll-to-last on mount, recap text, the 80-char last-assistant snippet,
 * Continue focusing the composer, per-mount dismiss, and the zero-message
 * no-pill. jsdom has no layout, so the scroll leg spies on
 * Element.prototype.scrollTop/scrollHeight (restored after the test).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import { chatSession, msg, stubChatFetch } from './streamTestUtils';

interface ScrollSpy {
  values: number[];
  restore(): void;
}

/** jsdom's scrollTop is inert (no layout); record sets and fake a height. */
function spyScroll(): ScrollSpy {
  const values: number[] = [];
  const scrollTopDescriptor = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollTop');
  const scrollHeightDescriptor = Object.getOwnPropertyDescriptor(Element.prototype, 'scrollHeight');
  Object.defineProperty(Element.prototype, 'scrollTop', {
    configurable: true,
    get: () => 0,
    set: (value: number) => values.push(value),
  });
  Object.defineProperty(Element.prototype, 'scrollHeight', {
    configurable: true,
    get: () => 500,
  });
  return {
    values,
    restore() {
      if (scrollTopDescriptor === undefined) {
        Reflect.deleteProperty(Element.prototype, 'scrollTop');
      } else {
        Object.defineProperty(Element.prototype, 'scrollTop', scrollTopDescriptor);
      }
      if (scrollHeightDescriptor === undefined) {
        Reflect.deleteProperty(Element.prototype, 'scrollHeight');
      } else {
        Object.defineProperty(Element.prototype, 'scrollHeight', scrollHeightDescriptor);
      }
    },
  };
}

let app: Awaited<ReturnType<typeof renderApp>> | undefined;
let scrollSpy: ScrollSpy | undefined;

beforeEach(() => {
  queryClient.clear();
});

afterEach(() => {
  app?.unmount();
  app = undefined;
  scrollSpy?.restore();
  scrollSpy = undefined;
  vi.unstubAllGlobals();
});

describe('ResumePill', () => {
  it('test_recap_pill_and_continue', async () => {
    const user = userEvent.setup();
    scrollSpy = spyScroll();
    const messages = [msg(1, 1, 'user', 'hola'), msg(2, 2, 'assistant', 'a'.repeat(100))];
    stubChatFetch({ detail: [{ body: chatSession(messages, { title: 'Hola chat' }) }] });
    app = await renderApp('/chat/2');

    // The pill renders once the detail carries messages.
    expect(await screen.findByTestId('resume-pill')).toBeInTheDocument();

    // Mounting scrolled the transcript to the last message.
    await vi.waitFor(() => expect(scrollSpy?.values).toContain(500));

    // Recap: last activity + turn count; the snippet is the verbatim first
    // 80 chars of the last assistant message (whitespace-collapsed).
    const recap = screen.getByTestId('recap-text');
    expect(recap).toHaveTextContent('Resumed');
    expect(recap).toHaveTextContent('last activity');
    expect(recap).toHaveTextContent('2 turns');
    expect(screen.getByTestId('recap-snippet').textContent).toBe('a'.repeat(80));

    // Continue focuses the composer.
    await user.click(screen.getByTestId('continue-button'));
    expect(document.activeElement).toBe(screen.getByRole('textbox'));

    // Dismiss hides the pill — for this mount only.
    await user.click(screen.getByTestId('dismiss-pill'));
    expect(screen.queryByTestId('resume-pill')).toBeNull();
    app.unmount();
    app = undefined;

    // A remount brings the pill back (dismiss is per-mount client state).
    app = await renderApp('/chat/2');
    expect(await screen.findByTestId('resume-pill')).toBeInTheDocument();
    app.unmount();
    app = undefined;
    queryClient.clear();

    // A zero-message session renders no pill.
    stubChatFetch({ detail: [{ body: chatSession([]) }] });
    app = await renderApp('/chat/2');
    expect(await screen.findByTestId('chat-page')).toBeInTheDocument();
    expect(screen.queryByTestId('resume-pill')).toBeNull();
  });
});
