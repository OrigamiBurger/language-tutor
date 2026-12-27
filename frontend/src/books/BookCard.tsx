/**
 * One library card (slice 2b, BOOK-1): title; «series name» · book N;
 * language + CEFR chips; page count and last used (decision 7's honest
 * placeholders — "0 pages" until 2c, "—" while null); Edit and Delete
 * actions with accessible names (G-9/G-10). Text buttons, not icons —
 * decision 12 adds no dependencies (@mui/icons-material is not in 0d's
 * set). Description stays off the card (compact) — it lives in the edit
 * dialog and the GET detail payload.
 */

import { Box, Button, Chip, Paper, Typography } from '@mui/material';

import type { Book } from './types';

export interface BookCardProps {
  book: Book;
  onEdit(): void;
  onDelete(): void;
}

export function BookCard({ book, onEdit, onDelete }: BookCardProps) {
  return (
    <Paper
      variant="outlined"
      data-testid={`book-card-${book.id}`}
      sx={{ p: 2, display: 'flex', gap: 2, alignItems: 'center', justifyContent: 'space-between' }}
    >
      <Box>
        <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
          {book.title}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          «{book.series_name}» · book {book.series_position}
        </Typography>
        <Box sx={{ display: 'flex', gap: 1, mt: 0.5, alignItems: 'center', flexWrap: 'wrap' }}>
          <Chip size="small" label={book.target_language} data-testid={`book-lang-${book.id}`} />
          <Chip
            size="small"
            variant="outlined"
            label={book.cefr_level}
            data-testid={`book-cefr-${book.id}`}
          />
          <Typography variant="body2">{book.page_count} pages</Typography>
          <Typography variant="body2" color="text.secondary">
            Last used: {book.last_used_at === null ? '—' : book.last_used_at}
          </Typography>
        </Box>
      </Box>
      <Box sx={{ display: 'flex', gap: 0.5, flexShrink: 0 }}>
        <Button
          size="small"
          aria-label={`Edit ${book.title}`}
          onClick={onEdit}
          data-testid={`edit-book-${book.id}`}
        >
          Edit
        </Button>
        <Button
          size="small"
          aria-label={`Delete ${book.title}`}
          onClick={onDelete}
          data-testid={`delete-book-${book.id}`}
        >
          Delete
        </Button>
      </Box>
    </Paper>
  );
}
