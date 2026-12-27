/**
 * Markdown rendering (1c decision 2): `react-markdown` + `remark-gfm`
 * (tables for G-4), never `rehype-raw` — react-markdown escapes raw HTML by
 * default (observed at scaffold: `<script>` renders as `&lt;script&gt;`
 * text), so model-output HTML shows as text and cannot execute (G-4's
 * acceptance). No `dangerouslySetInnerHTML` anywhere in this slice.
 */

import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export interface MarkdownProps {
  children: string;
}

export function Markdown({ children }: MarkdownProps) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>;
}
