/**
 * New-session sheet (1c decision 11 — screen 2, a modal owned by 1c): mode
 * fixed to chat (honest copy), topic tags added as chips (client-validated
 * to 1b decision 11's bounds — 1–80 chars each, ≤ 20), depth select,
 * learning-stance switch (default on). Target language is not shown — the
 * server-side profile default applies at creation (no profile-read endpoint
 * until 5b). Create → `POST /api/sessions` → navigate to `/chat/$id`;
 * Escape closes without creating (0d convention); a failed create renders
 * an inline field-level message and keeps the sheet open with its inputs
 * intact (T-1c-1).
 */

import { useState, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography,
} from '@mui/material';

import { ApiError, apiFetch } from '../api/client';
import {
  DEPTH_LABELS,
  DEPTHS,
  MAX_TAGS,
  TAG_MAX,
  type SessionDepth,
  type SessionDetail,
} from './types';

export interface NewSessionSheetProps {
  open: boolean;
  onClose(): void;
  onCreated(sessionId: number): void;
}

export function NewSessionSheet({ open, onClose, onCreated }: NewSessionSheetProps) {
  const [tags, setTags] = useState<ReadonlyArray<string>>([]);
  const [tagInput, setTagInput] = useState('');
  const [tagError, setTagError] = useState<string | null>(null);
  const [depth, setDepth] = useState<SessionDepth>('standard');
  const [stance, setStance] = useState(true);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<ApiError | null>(null);

  // Decision 11's client-side mirror of 1b decision 11's tag bounds.
  const addTag = () => {
    const name = tagInput.trim();
    if (name === '' || name.length > TAG_MAX) {
      setTagError(`Tags are 1–${TAG_MAX} characters.`);
      return;
    }
    if (tags.length >= MAX_TAGS) {
      setTagError(`At most ${MAX_TAGS} tags per session.`);
      return;
    }
    setTags((prev) => [...prev, name]);
    setTagInput('');
    setTagError(null);
  };

  const onTagKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      addTag();
    }
  };

  const create = async () => {
    setCreating(true);
    setCreateError(null);
    try {
      // Decision 11: no target_language — the server snapshot applies.
      const session = await apiFetch<SessionDetail>('/api/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'chat', tags, depth, learning_stance: stance }),
      });
      onCreated(session.id);
    } catch (error) {
      setCreateError(error instanceof ApiError ? error : null);
    } finally {
      setCreating(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>New session</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Typography>
            Mode: chat — voice, lesson, and quiz modes arrive with their phases.
          </Typography>
          <Box>
            <Box sx={{ display: 'flex', gap: 1 }}>
              <TextField
                label="Topic tag"
                value={tagInput}
                onChange={(event) => setTagInput(event.target.value)}
                onKeyDown={onTagKeyDown}
                fullWidth
              />
              <Button onClick={addTag}>Add tag</Button>
            </Box>
            {tagError !== null && (
              <Alert severity="error" role="alert" data-testid="tag-error" sx={{ mt: 1 }}>
                {tagError}
              </Alert>
            )}
            {tags.length > 0 && (
              <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1 }}>
                {tags.map((tag) => (
                  <Chip
                    key={tag}
                    label={tag}
                    onDelete={() => setTags((prev) => prev.filter((t) => t !== tag))}
                  />
                ))}
              </Box>
            )}
          </Box>
          <Box>
            <TextField
              select
              label="Depth"
              value={depth}
              onChange={(event) => setDepth(event.target.value as SessionDepth)}
              fullWidth
            >
              {DEPTHS.map((option) => (
                <MenuItem key={option} value={option}>
                  {DEPTH_LABELS[option]}
                </MenuItem>
              ))}
            </TextField>
          </Box>
          <FormControlLabel
            control={
              <Switch checked={stance} onChange={(event) => setStance(event.target.checked)} />
            }
            label="Learning session"
          />
          {createError !== null && (
            <Alert severity="error" role="alert" data-testid="create-error">
              {createError.message} ({createError.code})
            </Alert>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button onClick={() => void create()} disabled={creating} data-testid="create-button">
          Create
        </Button>
      </DialogActions>
    </Dialog>
  );
}
