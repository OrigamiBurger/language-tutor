/**
 * Textbook library screen (slice 2b — `/books`, 0d's path swapped by 2b):
 * search + language/level filters + one-click series chips (BOOK-1's
 * "switching between series is one click") over the flat book list,
 * grouped client-side under series headings (decision 8 — the payload is
 * already in total order). Mutations invalidate `books.all` + `series.all`
 * (counts and chips change with them). G-15's states: pending → skeleton,
 * error → banner + retry (G-8), empty library → guidance + Add, no
 * matches → guidance + Clear filters.
 */

import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Box, Button, Chip, MenuItem, Skeleton, TextField, Typography } from '@mui/material';

import { ApiError, apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';
import { EmptyState } from '../app/EmptyState';
import { LANGUAGES, LANGUAGE_LABELS } from '../chat/types';
import { BookCard } from './BookCard';
import { BookFormDialog } from './BookFormDialog';
import { DeleteBookDialog } from './DeleteBookDialog';
import type { Book, Series } from './types';
import { CEFR_LEVELS } from './types';

/** Non-empty params only — the server treats empty as no filter (decision
 *  9), and the key/URL stay stable across no-op changes (1e's precedent). */
function booksUrl(language: string, level: string, q: string): string {
  const params = new URLSearchParams();
  if (language !== '') params.set('language', language);
  if (level !== '') params.set('level', level);
  if (q !== '') params.set('q', q);
  const query = params.toString();
  return query === '' ? '/api/books' : `/api/books?${query}`;
}

interface SeriesGroup {
  series_id: number;
  series_name: string;
  books: Book[];
}

/** Consecutive-run grouping: the API's total order (decision 8) keeps each
 *  series' books contiguous, so runs preserve both grouping and order. */
function groupBySeries(books: ReadonlyArray<Book>): SeriesGroup[] {
  const groups: SeriesGroup[] = [];
  for (const book of books) {
    const last = groups[groups.length - 1];
    if (last !== undefined && last.series_id === book.series_id) {
      last.books.push(book);
    } else {
      groups.push({ series_id: book.series_id, series_name: book.series_name, books: [book] });
    }
  }
  return groups;
}

export function BookLibraryPage() {
  const queryClient = useQueryClient();
  const [q, setQ] = useState('');
  const [language, setLanguage] = useState('');
  const [level, setLevel] = useState('');
  const [seriesId, setSeriesId] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Book | null>(null);
  const [deleting, setDeleting] = useState<Book | null>(null);

  const books = useQuery({
    queryKey: queryKeys.books.all({ language, level, q }),
    queryFn: () => apiFetch<Book[]>(booksUrl(language, level, q)),
  });
  const seriesList = useQuery({
    queryKey: queryKeys.series.all(),
    queryFn: () => apiFetch<Series[]>('/api/series'),
  });

  const removeBook = useMutation({
    mutationFn: (id: number) => apiFetch<void>(`/api/books/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.books.all() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.series.all() });
    },
  });

  const clearFilters = () => {
    setQ('');
    setLanguage('');
    setLevel('');
    setSeriesId(null);
  };

  const filtersActive = q !== '' || language !== '' || level !== '' || seriesId !== null;
  const all = books.data ?? [];
  const visible = seriesId === null ? all : all.filter((book) => book.series_id === seriesId);
  const groups = groupBySeries(visible);
  const noMatches = visible.length === 0 && (all.length > 0 || filtersActive);

  return (
    <Box data-testid="book-library-page" sx={{ display: 'grid', gap: 2, maxWidth: 860 }}>
      <Typography component="h1" variant="h4">
        Textbook library
      </Typography>
      <Box
        data-testid="book-toolbar"
        sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}
      >
        <TextField
          label="Search books"
          value={q}
          onChange={(event) => setQ(event.target.value)}
          data-testid="search-input"
          sx={{ minWidth: 240 }}
        />
        <TextField
          select
          label="Language"
          value={language}
          onChange={(event) => setLanguage(event.target.value)}
          data-testid="language-filter"
          sx={{ minWidth: 170 }}
        >
          <MenuItem value="">All languages</MenuItem>
          {LANGUAGES.map((value) => (
            <MenuItem key={value} value={value}>
              {LANGUAGE_LABELS[value]}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          select
          label="CEFR level"
          value={level}
          onChange={(event) => setLevel(event.target.value)}
          data-testid="level-filter"
          sx={{ minWidth: 140 }}
        >
          <MenuItem value="">All levels</MenuItem>
          {CEFR_LEVELS.map((value) => (
            <MenuItem key={value} value={value}>
              {value}
            </MenuItem>
          ))}
        </TextField>
        <Button
          onClick={() => {
            setEditing(null);
            setFormOpen(true);
          }}
          data-testid="add-book"
        >
          Add book
        </Button>
      </Box>
      <Box
        role="group"
        aria-label="Filter by series"
        data-testid="series-chips"
        sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}
      >
        <Chip
          component="button"
          label="All"
          aria-pressed={seriesId === null}
          onClick={() => setSeriesId(null)}
          data-testid="series-chip-all"
        />
        {(seriesList.data ?? []).map((entry) => (
          <Chip
            key={entry.id}
            component="button"
            label={entry.name}
            aria-pressed={seriesId === entry.id}
            onClick={() => setSeriesId(entry.id)}
            data-testid={`series-chip-${entry.id}`}
          />
        ))}
      </Box>
      {books.isPending && (
        <Box data-testid="books-skeleton" sx={{ display: 'grid', gap: 1 }}>
          <Skeleton variant="rounded" height={96} />
          <Skeleton variant="rounded" height={96} />
        </Box>
      )}
      {books.isError && (
        <Box>
          <Alert severity="error" role="alert" data-testid="books-error" sx={{ mb: 1 }}>
            {books.error instanceof ApiError
              ? `${books.error.message} (${books.error.code})`
              : 'Could not load the library.'}
          </Alert>
          <Button onClick={() => void books.refetch()}>Retry</Button>
        </Box>
      )}
      {books.data !== undefined && all.length === 0 && !filtersActive && (
        <EmptyState
          title="No books yet"
          hint="Add your first book to start capturing exercises."
          action={
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
              data-testid="add-book-empty"
            >
              Add book
            </Button>
          }
        />
      )}
      {books.data !== undefined && noMatches && (
        <Box data-testid="no-matches">
          <Typography>No books match.</Typography>
          <Button onClick={clearFilters} data-testid="clear-filters">
            Clear filters
          </Button>
        </Box>
      )}
      {groups.map((group) => (
        <Box key={group.series_id} data-testid={`series-group-${group.series_id}`}>
          <Typography component="h2" variant="h6" sx={{ mb: 1 }}>
            {group.series_name}
          </Typography>
          <Box sx={{ display: 'grid', gap: 1 }}>
            {group.books.map((book) => (
              <BookCard
                key={book.id}
                book={book}
                onEdit={() => {
                  setEditing(book);
                  setFormOpen(true);
                }}
                onDelete={() => setDeleting(book)}
              />
            ))}
          </Box>
        </Box>
      ))}
      <BookFormDialog
        open={formOpen}
        mode={editing === null ? 'create' : 'edit'}
        book={editing}
        series={seriesList.data ?? []}
        onClose={() => setFormOpen(false)}
      />
      <DeleteBookDialog
        book={deleting}
        onClose={() => setDeleting(null)}
        onConfirm={(book) => {
          setDeleting(null);
          removeBook.mutate(book.id);
        }}
      />
    </Box>
  );
}
