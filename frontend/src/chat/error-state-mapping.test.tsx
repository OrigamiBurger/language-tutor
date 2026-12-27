/**
 * Slice 1f frontend: T-1f-7 (G-8 polish — decision 10's audit). Every
 * code reachable on the chat surface maps to a specific banner (the
 * server's message + the code — never a generic error) with a retry or fix
 * affordance: the composer stays enabled with the draft restored (the
 * resend path G-8 names), and model_not_configured carries the /settings
 * fix link. `not_found` is deliberately absent — 1c decision 13 routes it
 * to guidance + the History link, not a banner (ChatPage.test.tsx pins
 * that leg). Mechanisms per leg: in-band SSE `error` events, pre-stream
 * HTTP envelopes, and the fetch-level rejection (backend down).
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { NETWORK_ERROR_MESSAGE } from '../api/client';
import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import { chatSession, ev, stubChatFetch } from './streamTestUtils';

const COMPOSER = { name: /message/i } as const;
const textbox = () => screen.getByRole('textbox', COMPOSER);

/** 1c decision 13's specific conflict copy (the banner's conflict leg). */
const CONFLICT_MESSAGE = 'A reply is already streaming in this session';

interface Case {
  code: string;
  /** The specific message the banner must show (conflict shows its own copy). */
  message: string;
  /** event = in-band SSE error; http = pre-stream envelope; reject = fetch down. */
  leg: 'event' | 'http' | 'reject';
  status?: number;
}

const CASES: Case[] = [
  {
    code: 'model_unreachable',
    message: 'Could not reach the model endpoint.',
    leg: 'event',
  },
  { code: 'model_error', message: 'The model endpoint returned a bad response.', leg: 'event' },
  {
    code: 'model_timeout',
    message: 'The model endpoint stopped responding in time.',
    leg: 'event',
  },
  { code: 'conflict', message: CONFLICT_MESSAGE, leg: 'http', status: 409 },
  {
    code: 'model_not_configured',
    message: 'Model settings are incomplete.',
    leg: 'http',
    status: 409,
  },
  {
    code: 'db_unavailable',
    message: 'Database is not reachable. Your data may be intact — see recovery guidance.',
    leg: 'http',
    status: 503,
  },
  {
    code: 'storage_full',
    message: 'Storage is full or the media directory is unwritable.',
    leg: 'http',
    status: 507,
  },
  { code: 'internal', message: 'Internal server error.', leg: 'http', status: 500 },
  { code: 'network_error', message: NETWORK_ERROR_MESSAGE, leg: 'reject' },
];

describe('chat error-state mapping (G-8 audit)', () => {
  beforeEach(() => {
    queryClient.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('test_every_reachable_code_has_a_specific_banner', async () => {
    const user = userEvent.setup();

    for (const c of CASES) {
      const plan =
        c.leg === 'event'
          ? {
              chunks: [
                ev('metadata', { model: 'm' }),
                ev('delta', { text: 'par' }),
                ev('error', { code: c.code, message: c.message, details: {} }),
              ],
              hang: false,
            }
          : c.leg === 'reject'
            ? { reject: true }
            : {
                http: c.status,
                envelope: { error: { code: c.code, message: c.message, details: {} } },
              };
      stubChatFetch({ detail: [{ body: chatSession([]) }], streams: [plan] });
      const app = await renderApp('/chat/1');
      await screen.findByRole('textbox', COMPOSER);
      await user.type(textbox(), 'hola');
      await user.keyboard('{Enter}');

      // Specific banner: the code AND its message — never generic.
      const banner = await screen.findByTestId('error-banner');
      expect(banner.textContent).toContain(c.code);
      expect(banner.textContent).toContain(c.message);

      // Retry affordance: the composer is usable with the draft restored
      // (G-8's resend path); the fix link for the configuration class.
      expect(textbox()).toBeEnabled();
      expect(textbox()).toHaveValue('hola');
      if (c.code === 'model_not_configured') {
        expect(screen.getByRole('link', { name: /configure the model/i })).toHaveAttribute(
          'href',
          expect.stringContaining('/settings'),
        );
      }
      app.unmount();
      queryClient.clear();
    }

    // Validation 400s (the depth PATCH leg — the select cannot produce an
    // invalid value; the server-rejection path is what the UI owns).
    stubChatFetch({
      detail: [{ body: chatSession([]) }],
      patch: [
        {
          status: 400,
          body: {
            error: {
              code: 'validation',
              message: 'The request failed validation.',
              details: { field: 'depth' },
            },
          },
        },
      ],
    });
    const app = await renderApp('/chat/1');
    await screen.findByTestId('chat-page');
    await user.click(screen.getByRole('combobox', { name: /depth/i }));
    await user.click(await screen.findByRole('option', { name: 'Deep' }));
    const banner = await screen.findByTestId('error-banner');
    expect(banner.textContent).toContain('validation');
    expect(banner.textContent).toContain('The request failed validation.');
    app.unmount();
  });
});
