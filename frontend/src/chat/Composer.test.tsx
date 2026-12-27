/**
 * T-1c-4 — CHAT-8 partial (decisions 8/9): chips send on click and dismiss
 * permanently for the page; Enter sends, Shift+Enter newlines; empty/
 * whitespace send blocked; > 2,000 chars shows the warning strip and the
 * send-confirm dialog gates the send (the summarize action is 1d).
 */

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';

import { Composer } from './Composer';
import { SuggestedChips } from './SuggestedChips';
import { LONG_PASTE_THRESHOLD, SUGGESTED_CHIPS } from './types';

const LONG_TEXT = 'x'.repeat(LONG_PASTE_THRESHOLD + 1);

/** The composer is controlled — a minimal owner harness for the rules. */
function Harness({ onSend }: { onSend: (text: string) => void }) {
  const [value, setValue] = useState('');
  return (
    <Composer
      value={value}
      onChange={setValue}
      onSend={onSend}
      streaming={false}
      onStop={() => {}}
    />
  );
}

describe('Composer + SuggestedChips', () => {
  it('test_chips_rules_and_long_paste', async () => {
    const user = userEvent.setup();

    // -- chips: send on click; dismiss permanently for the page (decision 8)
    const onSend = vi.fn();
    render(<SuggestedChips onSend={onSend} />);
    await user.click(screen.getByText(SUGGESTED_CHIPS[0]));
    expect(onSend).toHaveBeenCalledWith(SUGGESTED_CHIPS[0]);
    await user.click(screen.getByLabelText(`Dismiss suggestion: ${SUGGESTED_CHIPS[0]}`));
    expect(screen.queryByText(SUGGESTED_CHIPS[0])).not.toBeInTheDocument();
    // Permanently: a later interaction does not bring the chip back.
    await user.click(screen.getByText(SUGGESTED_CHIPS[1]));
    expect(onSend).toHaveBeenLastCalledWith(SUGGESTED_CHIPS[1]);
    expect(screen.queryByText(SUGGESTED_CHIPS[0])).not.toBeInTheDocument();

    // -- composer rules (decision 9) ----------------------------------------
    const send = vi.fn();
    render(<Harness onSend={send} />);
    const textbox = screen.getByRole('textbox', { name: /message/i });

    // Empty/whitespace send blocked — no send, Send disabled.
    await user.type(textbox, '   ');
    expect(screen.getByTestId('send-button')).toBeDisabled();
    fireEvent.keyDown(textbox, { key: 'Enter' });
    expect(send).not.toHaveBeenCalled();

    // Shift+Enter only newlines; Enter sends.
    fireEvent.keyDown(textbox, { key: 'Enter', shiftKey: true });
    expect(send).not.toHaveBeenCalled();
    fireEvent.change(textbox, { target: { value: 'hola' } });
    fireEvent.keyDown(textbox, { key: 'Enter' });
    expect(send).toHaveBeenCalledWith('hola');

    // Long paste: warning strip + confirm gates the send (decision 9).
    fireEvent.change(textbox, { target: { value: LONG_TEXT } });
    expect(screen.getByTestId('paste-warning')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('send-button'));
    expect(await screen.findByTestId('send-confirm-text')).toBeInTheDocument();
    expect(send).toHaveBeenCalledTimes(1); // gated until confirmed (the 'hola' send)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(send).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId('send-button'));
    fireEvent.click(screen.getByRole('button', { name: 'Send as-is' }));
    expect(send).toHaveBeenCalledTimes(2);
    expect(send).toHaveBeenLastCalledWith(LONG_TEXT);
  });
});
