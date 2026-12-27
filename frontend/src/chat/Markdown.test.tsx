/**
 * T-1c-6 — G-4 acceptance (decision 2): headings, lists, GFM tables, and
 * emphasis render; raw HTML in model output shows as text and creates no
 * script element (react-markdown without rehype-raw escapes HTML — the
 * property was verified at scaffold; this test pins it).
 */

import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';

import { Markdown } from './Markdown';

const SAMPLE = [
  '# Heading',
  '',
  '- one',
  '- two',
  '',
  '| verb | meaning |',
  '| --- | --- |',
  '| hablo | I speak |',
  '',
  '**bold** and *emphasis*.',
  '',
  '<script>alert(1)</script>',
].join('\n');

describe('Markdown', () => {
  it('test_markdown_render_and_no_raw_html', () => {
    render(<Markdown>{SAMPLE}</Markdown>);

    // G-4's shapes render.
    expect(screen.getByRole('heading', { name: 'Heading' })).toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'verb' })).toBeInTheDocument();
    expect(screen.getByText('I speak')).toBeInTheDocument();
    expect(screen.getByText('bold')).toBeInTheDocument();
    expect(screen.getByText('emphasis')).toBeInTheDocument();

    // `<script>` shows as text and creates no script element (G-4).
    expect(screen.getByText('<script>alert(1)</script>')).toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
  });
});
