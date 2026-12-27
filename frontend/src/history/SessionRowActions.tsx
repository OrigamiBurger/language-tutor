/**
 * Per-row management actions (slice 1e, HIST-3): rename (inline input —
 * Enter commits the PATCH, Escape cancels, blur commits; empty is blocked
 * client-side so the 400 stays unreachable), pin (labeled toggle with
 * aria-pressed), and a tag editor popover (remove controls + add input;
 * every change commits the replaced list via one PATCH — decision 2).
 * The wrapper stops propagation: the row itself opens the session on
 * click/Enter (the design's keyboard spec) and actions must not trigger
 * it. Bounds are mirrored client-side (≤ 20 tags, 1–80 chars each) so the
 * server's 400 is unreachable from the UI.
 */

import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import { Box, Button, Chip, Popover, TextField } from '@mui/material';

import { MAX_TAGS, TAG_MAX, type SessionSummary } from '../chat/types';

export interface SessionRowActionsProps {
  session: SessionSummary;
  onPatch(fields: Record<string, unknown>): void;
}

export function SessionRowActions({ session, onPatch }: SessionRowActionsProps) {
  const [renaming, setRenaming] = useState(false);
  const [draft, setDraft] = useState(session.title);
  const [tagAnchor, setTagAnchor] = useState<HTMLElement | null>(null);
  const [tagDraft, setTagDraft] = useState('');
  const renameInputRef = useRef<HTMLInputElement | null>(null);
  const committedRef = useRef(false);

  // Focus the rename input when it opens — the autoFocus prop is a11y-flagged
  // (jsx-a11y/no-autofocus); programmatic focus keeps the same behavior.
  useEffect(() => {
    if (renaming) renameInputRef.current?.focus();
  }, [renaming]);

  const stop = (event: ReactMouseEvent | ReactKeyboardEvent) => event.stopPropagation();

  const startRename = () => {
    committedRef.current = false;
    setDraft(session.title);
    setRenaming(true);
  };

  const commitRename = () => {
    if (committedRef.current) return; // Enter + blur must not double-PATCH
    committedRef.current = true;
    setRenaming(false);
    const title = draft.trim();
    // Client blocks empty (1e's failure table); unchanged text is a no-op.
    if (title !== '' && title !== session.title) onPatch({ title });
  };

  const addTag = () => {
    const name = tagDraft.trim();
    if (name === '' || name.length > TAG_MAX || session.tags.length >= MAX_TAGS) return;
    onPatch({ tags: [...session.tags, name] });
    setTagDraft('');
  };

  return (
    <Box
      data-testid={`row-actions-${session.id}`}
      onClick={stop}
      onKeyDown={stop}
      sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}
    >
      {renaming ? (
        <TextField
          size="small"
          label="Title"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') commitRename();
            if (event.key === 'Escape') setRenaming(false);
          }}
          onBlur={commitRename}
          inputRef={renameInputRef}
          data-testid="rename-input"
          sx={{ minWidth: 180 }}
        />
      ) : (
        <Button size="small" onClick={startRename} data-testid={`rename-${session.id}`}>
          Rename
        </Button>
      )}
      <Button
        size="small"
        aria-pressed={session.pinned}
        onClick={() => onPatch({ pinned: !session.pinned })}
        data-testid={`pin-${session.id}`}
      >
        Pin
      </Button>
      <Button
        size="small"
        onClick={(event) => setTagAnchor(event.currentTarget)}
        data-testid={`tags-${session.id}`}
      >
        Tags
      </Button>
      <Popover open={tagAnchor !== null} anchorEl={tagAnchor} onClose={() => setTagAnchor(null)}>
        <Box data-testid="tag-popover" sx={{ p: 2, display: 'grid', gap: 1, minWidth: 240 }}>
          {session.tags.length === 0 && <Chip size="small" variant="outlined" label="No tags" />}
          {session.tags.map((tag) => (
            <Box key={tag} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Chip size="small" label={tag} data-testid={`tag-${session.id}-${tag}`} />
              <Button
                size="small"
                aria-label={`Remove tag ${tag}`}
                onClick={() => onPatch({ tags: session.tags.filter((t) => t !== tag) })}
                data-testid={`remove-tag-${session.id}-${tag}`}
              >
                ✕
              </Button>
            </Box>
          ))}
          <Box sx={{ display: 'flex', gap: 0.5 }}>
            <TextField
              size="small"
              label="Add tag"
              value={tagDraft}
              onChange={(event) => setTagDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') addTag();
              }}
              data-testid={`tag-input-${session.id}`}
            />
            <Button size="small" onClick={addTag} data-testid={`tag-add-${session.id}`}>
              Add
            </Button>
          </Box>
        </Box>
      </Popover>
    </Box>
  );
}
