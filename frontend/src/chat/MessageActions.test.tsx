/**
 * T-1c-5 — CHAT-7 partial (decision 7): Copy writes the message to the
 * clipboard (failure → banner, no crash); Explain simpler / Go deeper send
 * their fixed learner-side templates as user messages; no audio/flashcard/
 * quiz actions render (those arrive with 4c/3d/3c — no stub buttons).
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { EXPLAIN_SIMPLER_TEXT, GO_DEEPER_TEXT } from './types';
import { MessageActions } from './MessageActions';

function stubClipboard(write: ReturnType<typeof vi.fn>): void {
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText: write },
  });
}

describe('MessageActions', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('test_tutor_message_actions', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    const write = vi.fn().mockResolvedValue(undefined);
    stubClipboard(write);
    const first = render(<MessageActions text="hola mundo" onSend={onSend} />);

    await user.click(screen.getByRole('button', { name: 'Copy' }));
    expect(write).toHaveBeenCalledWith('hola mundo');
    expect(screen.queryByTestId('copy-error')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Explain simpler' }));
    expect(onSend).toHaveBeenLastCalledWith(EXPLAIN_SIMPLER_TEXT);
    await user.click(screen.getByRole('button', { name: 'Go deeper' }));
    expect(onSend).toHaveBeenLastCalledWith(GO_DEEPER_TEXT);

    // No stub actions for later slices (the CHAT-7 deferrals).
    for (const name of [/play/i, /replay/i, /flashcard/i, /quiz/i]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    first.unmount();

    // Clipboard unavailable/denied → banner, never a crash (failure table).
    stubClipboard(vi.fn().mockRejectedValue(new Error('denied')));
    render(<MessageActions text="x" onSend={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'Copy' }));
    expect(await screen.findByTestId('copy-error')).toHaveTextContent('Copy failed.');
  });
});
