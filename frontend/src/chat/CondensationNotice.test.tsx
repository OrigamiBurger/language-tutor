/**
 * Slice 1f frontend: T-1f-6 (G-7 acceptance — "warning appears, summary is
 * viewable"; decision 5). The notice renders iff `summary_upto > 0`;
 * "View summary" opens the full `summary_text` (whitespace-preserved);
 * Escape closes; dismiss is per-mount; the transcript region and the recap
 * pill render as 1c/1e shipped them (the pill's summary integration was
 * declined — decision 5).
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { CondensationNotice } from './CondensationNotice';
import { ResumePill } from './ResumePill';
import { Transcript } from './Transcript';
import { chatSession, msg } from './streamTestUtils';
import type { ChatMessage, SessionDetail } from './types';

const SUMMARY = 'Goal: order food in Mexico City.\nDecided: practice greetings first.';

function session(overrides: Record<string, unknown> = {}): SessionDetail {
  return {
    ...chatSession([msg(1, 1, 'user', 'hola'), msg(2, 2, 'assistant', 'hello')]),
    ...overrides,
  } as unknown as SessionDetail;
}

const messages = () =>
  [msg(1, 1, 'user', 'hola'), msg(2, 2, 'assistant', 'hello')] as unknown as ChatMessage[];

describe('CondensationNotice', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('test_disclosure_notice_and_dialog', async () => {
    const user = userEvent.setup();

    // summary_upto == 0 → the notice renders nothing (its condition).
    const zero = render(
      <CondensationNotice session={session({ summary_upto: 0, summary_text: '' })} />,
    );
    expect(screen.queryByTestId('condensation-notice')).not.toBeInTheDocument();
    zero.unmount();

    // summary_upto > 0 → the notice above the transcript; the transcript
    // region and the recap pill render unchanged beside it.
    render(
      <>
        <CondensationNotice session={session({ summary_upto: 2, summary_text: SUMMARY })} />
        <Transcript
          messages={messages()}
          transient={null}
          live=""
          onSend={() => {}}
          onOpenVersions={() => {}}
        />
        <ResumePill
          session={session({ summary_upto: 2, summary_text: SUMMARY })}
          onContinue={() => {}}
        />
      </>,
    );
    expect(screen.getByTestId('condensation-notice')).toBeInTheDocument();
    expect(screen.getByTestId('transcript')).toHaveTextContent('hello');
    expect(screen.getByTestId('resume-pill')).toBeInTheDocument();

    // "View summary" opens the dialog with the full summary_text.
    await user.click(screen.getByTestId('view-summary-button'));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(screen.getByTestId('summary-text').textContent).toBe(SUMMARY);

    // Escape closes (0d convention).
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    // Keyboard: Enter on the focused "View summary" button opens.
    screen.getByTestId('view-summary-button').focus();
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await vi.waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    // Dismiss hides per mount — a fresh mount shows it again.
    await user.click(screen.getByTestId('dismiss-notice'));
    expect(screen.queryByTestId('condensation-notice')).not.toBeInTheDocument();
    render(<CondensationNotice session={session({ summary_upto: 2, summary_text: SUMMARY })} />);
    expect(screen.getByTestId('condensation-notice')).toBeInTheDocument();
  });
});
