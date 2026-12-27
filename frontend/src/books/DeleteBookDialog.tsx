/**
 * Delete confirmation (slice 2b, §5's destructive-action rule): states
 * exactly what is removed — the book and its metadata; the series stays
 * (§8/decision 4). The archived 2c design's decision 12 updates this copy
 * to name page photos when pages land (pinned by T-2c-10). Focus starts
 * on Cancel; Escape/Cancel issue zero DELETEs; confirm hands the book to
 * the page's mutation.
 */

import { useEffect, useRef } from 'react';
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
} from '@mui/material';

import type { Book } from './types';

export interface DeleteBookDialogProps {
  book: Book | null;
  onClose(): void;
  onConfirm(book: Book): void;
}

export function DeleteBookDialog({ book, onClose, onConfirm }: DeleteBookDialogProps) {
  const cancelRef = useRef<HTMLButtonElement | null>(null);

  // Focus starts on Cancel (G-9). MUI's FocusTrap focuses the dialog root
  // in a parent effect — which runs after this child effect — so defer one
  // tick and win the last write (Cancel is inside the trap, so the trap's
  // enforce-focus leaves it alone). The `autoFocus` prop is a11y-flagged
  // (jsx-a11y/no-autofocus), so focus programmatically (SessionRowActions'
  // precedent).
  useEffect(() => {
    if (book === null) return;
    const id = window.setTimeout(() => cancelRef.current?.focus(), 0);
    return () => window.clearTimeout(id);
  }, [book]);

  return (
    <Dialog open={book !== null} onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>Delete book?</DialogTitle>
      <DialogContent>
        <DialogContentText data-testid="delete-confirm-text">
          Delete «{book?.title}»? This removes the book and its metadata. The series stays in your
          library.
        </DialogContentText>
      </DialogContent>
      <DialogActions>
        <Button ref={cancelRef} onClick={onClose} data-testid="delete-cancel">
          Cancel
        </Button>
        <Button
          color="error"
          onClick={() => {
            if (book !== null) onConfirm(book);
          }}
          data-testid="delete-confirm"
        >
          Delete
        </Button>
      </DialogActions>
    </Dialog>
  );
}
