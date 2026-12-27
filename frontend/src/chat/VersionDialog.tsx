/**
 * Version history dialog (1c decision 5 — CHAT-2): for an assistant message
 * with non-empty `versions`, lists the prior superseded ids oldest-first,
 * each fetched via 1b's by-id endpoint (`GET /api/messages/{id}` — reaches
 * any version). Fetches abort on close and the list re-reads on open (risk
 * table: open/close spam); a version id that 404s (deleted by
 * edit-truncation between read and click) shows the in-dialog banner
 * (decision 13's failure row).
 */

import { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  List,
  ListItem,
  Typography,
} from '@mui/material';

import { apiFetch } from '../api/client';
import type { ChatMessage } from './types';

interface VersionEntry {
  id: number;
  created_at: string;
  text: string;
}

export interface VersionDialogProps {
  /** The assistant message whose `versions` are listed; null = closed. */
  message: ChatMessage | null;
  onClose(): void;
}

export function VersionDialog({ message, onClose }: VersionDialogProps) {
  const [entries, setEntries] = useState<VersionEntry[]>([]);
  const [failed, setFailed] = useState(false);

  // Re-read on open, abort on close (message identity changes per open).
  useEffect(() => {
    if (message === null) return;
    const controller = new AbortController();
    let active = true;
    setEntries([]);
    setFailed(false);
    const versions = message.versions ?? [];
    void (async () => {
      const results = await Promise.all(
        versions.map(async (id): Promise<VersionEntry | null> => {
          try {
            const m = await apiFetch<{ id: number; created_at: string; text: string }>(
              `/api/messages/${id}`,
              { signal: controller.signal },
            );
            return { id: m.id, created_at: m.created_at, text: m.text };
          } catch {
            // not_found (edit-truncation race) or any fetch failure → the
            // entry drops out and the in-dialog banner shows; the list
            // re-reads on the next open.
            return null;
          }
        }),
      );
      if (!active) return;
      setEntries(results.filter((entry): entry is VersionEntry => entry !== null));
      setFailed(results.some((entry) => entry === null));
    })();
    return () => {
      active = false;
      controller.abort();
    };
  }, [message]);

  return (
    <Dialog open={message !== null} onClose={onClose} fullWidth maxWidth="sm" scroll="paper">
      <DialogTitle>Versions</DialogTitle>
      <DialogContent data-testid="version-dialog-content">
        {failed && (
          <Alert severity="error" role="alert" data-testid="version-error" sx={{ mb: 1 }}>
            Some versions could not be loaded.
          </Alert>
        )}
        <List sx={{ width: '100%' }}>
          {entries.map((entry) => (
            <ListItem key={entry.id} data-testid="version-entry">
              <Box>
                <Typography sx={{ whiteSpace: 'pre-wrap' }}>{entry.text}</Typography>
                <Typography variant="body2" color="text.secondary">
                  {entry.created_at}
                </Typography>
              </Box>
            </ListItem>
          ))}
        </List>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} data-testid="version-close">
          Close
        </Button>
      </DialogActions>
    </Dialog>
  );
}
