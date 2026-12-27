/**
 * Condensation disclosure (slice 1f, G-7 / decision 5): a dismissible
 * notice above the transcript, rendered iff the session carries a
 * condensation (`summary_upto > 0`); "View summary" opens the full
 * `summary_text` in a dialog (Escape closes — 0d convention). The recap
 * pill keeps 1e's deterministic composition (integration declined —
 * decision 5); the transcript rendering is untouched. Dismissal is
 * per-mount client state (1e's pill treatment, not 1c's page-lifetime
 * chip rule).
 */

import { useState } from 'react';
import {
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Typography,
} from '@mui/material';

import type { SessionDetail } from './types';

export interface CondensationNoticeProps {
  session: SessionDetail;
}

export function CondensationNotice({ session }: CondensationNoticeProps) {
  const [dismissed, setDismissed] = useState(false);
  const [open, setOpen] = useState(false);
  if (dismissed || session.summary_upto <= 0) return null;
  return (
    <Box
      role="note"
      data-testid="condensation-notice"
      sx={{
        display: 'flex',
        gap: 1,
        alignItems: 'center',
        flexWrap: 'wrap',
        p: 1,
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
      }}
    >
      <Typography variant="body2" data-testid="condensation-text">
        Earlier turns were summarized to keep the conversation going
      </Typography>
      <Button size="small" onClick={() => setOpen(true)} data-testid="view-summary-button">
        View summary
      </Button>
      <Button
        size="small"
        onClick={() => setDismissed(true)}
        aria-label="Dismiss condensation notice"
        data-testid="dismiss-notice"
      >
        Dismiss
      </Button>
      <SummaryDialog
        open={open}
        summaryText={session.summary_text}
        onClose={() => setOpen(false)}
      />
    </Box>
  );
}

export interface SummaryDialogProps {
  open: boolean;
  summaryText: string;
  onClose(): void;
}

/** The full summary, whitespace-preserved (decision 5). */
export function SummaryDialog({ open, summaryText, onClose }: SummaryDialogProps) {
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Conversation summary</DialogTitle>
      <DialogContent>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }} data-testid="summary-text">
          {summaryText}
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} data-testid="summary-close">
          Close
        </Button>
      </DialogActions>
    </Dialog>
  );
}
