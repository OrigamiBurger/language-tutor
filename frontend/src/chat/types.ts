/**
 * Chat data shapes (slice 1c): the 1b session/message objects with 1c's
 * additive amendments — `depth` on the session object (contracts registry:
 * Session.depth row) and `versions` on assistant messages (Assistant-message
 * `versions` row; user messages carry no key, the by-id payload is
 * unchanged). Mirrors `backend/sessions/services.py`'s payloads.
 */

export type SessionDepth = 'intro' | 'standard' | 'deep';

export interface ChatMessage {
  id: number;
  seq: number;
  role: 'user' | 'assistant';
  text: string;
  origin: 'typed' | 'voice';
  stopped: boolean;
  revealed: boolean;
  superseded: boolean;
  created_at: string;
  /** Assistant rows in the detail payload only: prior superseded assistant
   *  ids, oldest first, live rows only (1c decision 5). */
  versions?: number[];
}

export interface SessionDetail {
  id: number;
  mode: string;
  title: string;
  title_is_manual: boolean;
  target_language: string;
  origin: 'typed' | 'voice';
  learning_stance: boolean;
  depth: SessionDepth;
  pinned: boolean;
  summary_text: string;
  summary_upto: number;
  created_at: string;
  updated_at: string;
  tags: string[];
  message_count: number;
  messages: ChatMessage[];
}

/** 1b's documented session object without `messages` — the list-item shape
 *  (`session_payload` in services.py; the detail payload adds `messages`).
 *  1e's history rows and Home's card render this. */
export type SessionSummary = Omit<SessionDetail, 'messages'>;

/** 1a's Mode choices (models.py Mode) — the filter select's closed option
 *  set; only `chat` is written in Phase 1 (1a decision 11). */
export type SessionMode = 'chat' | 'voice' | 'lesson' | 'quiz' | 'exercise';

export const MODES: readonly SessionMode[] = ['chat', 'voice', 'lesson', 'quiz', 'exercise'];

export const MODE_LABELS: Record<SessionMode, string> = {
  chat: 'Chat',
  voice: 'Voice',
  lesson: 'Lesson',
  quiz: 'Quiz',
  exercise: 'Exercise',
};

/** 1a's Language choices — es-MX|ko-KR (1e's contract row). */
export type SessionLanguage = 'es-MX' | 'ko-KR';

export const LANGUAGES: readonly SessionLanguage[] = ['es-MX', 'ko-KR'];

export const LANGUAGE_LABELS: Record<SessionLanguage, string> = {
  'es-MX': 'Spanish (Mexico)',
  'ko-KR': 'Korean',
};

export const DEPTH_LABELS: Record<SessionDepth, string> = {
  intro: 'Intro',
  standard: 'Standard',
  deep: 'Deep',
};

export const DEPTHS: readonly SessionDepth[] = ['intro', 'standard', 'deep'];

/** 1b decision 11 bounds, mirrored client-side so the 400 is unreachable
 *  from the UI (1c decision 9). */
export const MAX_TEXT = 32_000;
export const MAX_TAGS = 20;
export const TAG_MAX = 80;
/** Decision 9's tunable long-paste threshold. */
export const LONG_PASTE_THRESHOLD = 2_000;

/** Decision 8: fixed preset chips (client state; model-generated suggestions
 *  are a later design decision). */
export const SUGGESTED_CHIPS: readonly string[] = [
  'Explain in simpler English',
  'Give another example',
  "Let's practice",
];

/** Decision 7: fixed learner-side action templates (the response behavior
 *  belongs to 1d's bundle). */
export const EXPLAIN_SIMPLER_TEXT = 'Please explain that in simpler English.';
export const GO_DEEPER_TEXT = 'Please go deeper on that.';
