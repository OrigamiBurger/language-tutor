/**
 * Add/edit book dialog (slice 2b): fields per the UI section — title,
 * target language (create-only; decision 6 hides it in edit mode), CEFR,
 * series (freeSolo Autocomplete over same-language series names — a typed
 * name creates the series, decision 2), position (≥ 1), description
 * (optional). A 400's `details.field` renders per field (decision 10);
 * non-validation errors banner. Submit POSTs/PATCHes the documented body,
 * then invalidates via `onSaved`. Escape closes without submitting
 * (0d convention); MUI Dialog restores focus to the invoking control.
 */

import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  Alert,
  Autocomplete,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
} from '@mui/material';

import { ApiError, apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';
import { LANGUAGES, LANGUAGE_LABELS } from '../chat/types';
import type { Book, Series } from './types';
import { CEFR_LEVELS } from './types';

/** Decision 10's bounds, mirrored as per-field error copy (the server is
 *  the source of truth — this maps its `details.field` to text). */
const FIELD_MESSAGES: Record<string, string> = {
  title: 'Enter a title (1-200 characters).',
  target_language: 'Choose a language.',
  cefr_level: 'Choose a CEFR level.',
  series_name: 'Enter a series name (1-80 characters).',
  series_position: 'Position must be a whole number of 1 or more.',
  description: 'Description must be 2000 characters or fewer.',
  body: 'Change at least one field.',
};

export interface BookFormDialogProps {
  open: boolean;
  mode: 'create' | 'edit';
  /** Edit mode only: the book being edited. */
  book: Book | null;
  series: ReadonlyArray<Series>;
  onClose(): void;
}

export function BookFormDialog({ open, mode, book, series, onClose }: BookFormDialogProps) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState('');
  const [language, setLanguage] = useState('es-MX');
  const [cefr, setCefr] = useState('A1');
  const [seriesName, setSeriesName] = useState('');
  const [position, setPosition] = useState('');
  const [description, setDescription] = useState('');
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Reset from the book each time the dialog opens (edit pre-fills).
  useEffect(() => {
    if (!open) return;
    setTitle(book?.title ?? '');
    setLanguage(book?.target_language ?? 'es-MX');
    setCefr(book?.cefr_level ?? 'A1');
    setSeriesName(book?.series_name ?? '');
    setPosition(book ? String(book.series_position) : '');
    setDescription(book?.description ?? '');
    setFieldErrors({});
    setFormError(null);
  }, [open, book]);

  // Decision 2/6: the series autocomplete suggests only same-language
  // series (create mode follows the language select; edit mode the book's
  // immutable language). Free text still allowed — it creates a series.
  const activeLanguage = mode === 'create' ? language : (book?.target_language ?? language);
  const seriesOptions = series
    .filter((entry) => entry.target_language === activeLanguage)
    .map((entry) => entry.name);

  const submit = async () => {
    setSaving(true);
    setFieldErrors({});
    setFormError(null);
    try {
      const body =
        mode === 'create'
          ? {
              title,
              target_language: language,
              cefr_level: cefr,
              series_name: seriesName,
              series_position: Number(position),
              description,
            }
          : {
              title,
              cefr_level: cefr,
              description,
              series_name: seriesName,
              series_position: Number(position),
            };
      if (mode === 'create') {
        await apiFetch<Book>('/api/books', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
      } else {
        await apiFetch<Book>(`/api/books/${book?.id}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
      }
      // Book counts and the chip list change with the write (UI section).
      void queryClient.invalidateQueries({ queryKey: queryKeys.books.all() });
      void queryClient.invalidateQueries({ queryKey: queryKeys.series.all() });
      onClose();
    } catch (error) {
      if (error instanceof ApiError && error.code === 'validation') {
        const field = error.details.field;
        if (typeof field === 'string') {
          setFieldErrors({ [field]: FIELD_MESSAGES[field] ?? error.message });
        } else {
          setFormError(error.message);
        }
      } else {
        setFormError(error instanceof ApiError ? error.message : 'Could not save the book.');
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{mode === 'create' ? 'Add book' : 'Edit book'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField
            label="Title"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            error={fieldErrors.title !== undefined}
            helperText={fieldErrors.title}
            fullWidth
          />
          {mode === 'create' && (
            <TextField
              select
              label="Target language"
              value={language}
              onChange={(event) => setLanguage(event.target.value)}
              error={fieldErrors.target_language !== undefined}
              helperText={fieldErrors.target_language}
              fullWidth
            >
              {LANGUAGES.map((value) => (
                <MenuItem key={value} value={value}>
                  {LANGUAGE_LABELS[value]}
                </MenuItem>
              ))}
            </TextField>
          )}
          <TextField
            select
            label="CEFR level"
            value={cefr}
            onChange={(event) => setCefr(event.target.value)}
            error={fieldErrors.cefr_level !== undefined}
            helperText={fieldErrors.cefr_level}
            fullWidth
          >
            {CEFR_LEVELS.map((value) => (
              <MenuItem key={value} value={value}>
                {value}
              </MenuItem>
            ))}
          </TextField>
          <Autocomplete
            freeSolo
            options={seriesOptions}
            value={seriesName}
            onInputChange={(_event, newValue) => setSeriesName(newValue)}
            renderInput={(params) => (
              <TextField
                {...params}
                label="Series"
                helperText={fieldErrors.series_name ?? 'Pick a series or type a new name.'}
                error={fieldErrors.series_name !== undefined}
                fullWidth
              />
            )}
          />
          <TextField
            label="Position"
            type="number"
            value={position}
            onChange={(event) => setPosition(event.target.value)}
            error={fieldErrors.series_position !== undefined}
            helperText={fieldErrors.series_position}
            fullWidth
          />
          <TextField
            label="Description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            error={fieldErrors.description !== undefined}
            helperText={fieldErrors.description}
            multiline
            minRows={2}
            fullWidth
          />
          {formError !== null && (
            <Alert severity="error" role="alert" data-testid="form-error">
              {formError}
            </Alert>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button onClick={() => void submit()} disabled={saving} data-testid="save-book">
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}
