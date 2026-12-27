/**
 * Book library data shapes (slice 2b): the 2b book/series objects.
 * Mirrors `backend/books/services.py`'s payloads. `page_count` /
 * `last_used_at` are decision 7's placeholder keys — 2c/2e/2f fill the
 * values with no type change.
 */

export interface Book {
  id: number;
  title: string;
  target_language: string;
  cefr_level: string;
  series_id: number;
  series_name: string;
  series_position: number;
  description: string;
  page_count: number;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface Series {
  id: number;
  name: string;
  target_language: string;
  book_count: number;
}

/** 1a's CefrLevel choices (A1..B2 — the same value set as the backend and
 *  LearnerProfile); the level filter's and form's closed option set. */
export const CEFR_LEVELS = ['A1', 'A2', 'B1', 'B2'] as const;
