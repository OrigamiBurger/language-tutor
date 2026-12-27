// score.js — shared scoring module for the 4a voice-feasibility spike.
//
// Dev-only throwaway code (slice 4a decision 2): lives under frontend/dev/,
// is never imported by app code, and is not part of any bundle. The probe page
// and the vitest tests import this same module, so live-displayed numbers and
// offline-rescored numbers cannot drift (decision 3).
//
// Pure functions only: no DOM, no network (T-4a-4 pins this in source).

/** Word-match rate at or above which "go" is reachable (decision 6; mirrors S1's 80% anchor). */
export const WORD_MATCH_GO = 0.8;
/** Word-match floor below which typed-primary is the honest verdict (decision 6). */
export const WORD_MATCH_FLOOR = 0.5;
/** Error rate at or above which a go-range word match degrades to conditional-go (decision 6). */
export const SYSTEMATIC_ERROR_RATE = 0.2;
/** STT end-of-speech → final p95 target ms (performance budgets; S3 decomposition bar). */
export const STT_FINAL_P95_TARGET_MS = 2000;
/** STT final-latency p95 risk line: beyond it the S3 budget is at risk (decision 6). */
export const STT_FINAL_P95_RISK_MS = 4000;
/** TTS speak() → onset p50 target ms (decision 9; a miss is an onset-slow note, never a verdict change). */
export const TTS_ONSET_P50_TARGET_MS = 500;

// Error classes that mark a platform-level failure when seen on every run
// (decision 6 step 1: unsupported). audio-capture is included: the failure-modes
// table makes a no-mic machine an "unsupported" verdict row, which is itself data.
const UNSUPPORTED_ERROR_CLASSES = new Set([
  'service-not-allowed',
  'language-not-supported',
  'network',
  'audio-capture',
]);

/**
 * Normalize text for matching (decision 4): Unicode NFC (Hangul jamo compose
 * into syllables), casefold (toLowerCase — the JS equivalent for es-MX/ko-KR;
 * ß / final-sigma cases do not arise in the corpus), punctuation replaced by a
 * space, whitespace collapsed, trimmed.
 * @param {unknown} text
 * @returns {string}
 */
export function normalize(text) {
  if (typeof text !== 'string') return '';
  return text.normalize('NFC').toLowerCase().replace(/\p{P}/gu, ' ').replace(/\s+/g, ' ').trim();
}

/** Normalized word tokens (empty string → no tokens). */
function tokens(text) {
  const normalized = normalize(text);
  return normalized === '' ? [] : normalized.split(' ');
}

/**
 * Word match rate (decision 4): expected words present in the transcript after
 * normalization / expected-word count, as a bag intersection over normalized
 * word tokens — a duplicate expected word consumes one transcript occurrence
 * per instance (T-4a-1 pins the duplicate handling).
 * Empty transcript → 0. Empty expected → 0 (defensive; corpus phrases are
 * never empty).
 * @param {string} expected
 * @param {string} transcript
 * @returns {number} rate in [0, 1]
 */
export function wordMatch(expected, transcript) {
  const exp = tokens(expected);
  if (exp.length === 0) return 0;
  const counts = new Map();
  for (const word of tokens(transcript)) {
    counts.set(word, (counts.get(word) ?? 0) + 1);
  }
  let matched = 0;
  for (const word of exp) {
    const remaining = counts.get(word) ?? 0;
    if (remaining > 0) {
      matched += 1;
      counts.set(word, remaining - 1);
    }
  }
  return matched / exp.length;
}

/**
 * True when the only difference between expected and transcript is spacing
 * (word segmentation): the normalized forms differ, but are equal once all
 * whitespace is removed. Decision 4's separate tally class for Hangul — data,
 * not a fix; T-4a-1 pins it (tallied, not failed).
 * @param {string} expected
 * @param {string} transcript
 * @returns {boolean}
 */
export function spacingOnly(expected, transcript) {
  const a = normalize(expected);
  const b = normalize(transcript);
  if (a === b) return false;
  return a.replaceAll(' ', '') === b.replaceAll(' ', '');
}

/**
 * WER (decision 4): word-token edit distance / expected-word count on
 * normalized sequences. Empty expected → 0 when the transcript is also empty,
 * else 1 (defensive; corpus phrases are never empty).
 * @param {string} expected
 * @param {string} transcript
 * @returns {number}
 */
export function wer(expected, transcript) {
  const exp = tokens(expected);
  const got = tokens(transcript);
  if (exp.length === 0) return got.length === 0 ? 0 : 1;
  // Row-wise Levenshtein DP over word tokens.
  let prev = Array.from({ length: got.length + 1 }, (_, j) => j);
  for (let i = 1; i <= exp.length; i += 1) {
    const cur = [i];
    for (let j = 1; j <= got.length; j += 1) {
      cur[j] = Math.min(
        prev[j] + 1, // deletion
        cur[j - 1] + 1, // insertion
        prev[j - 1] + (exp[i - 1] === got[j - 1] ? 0 : 1), // substitution / match
      );
    }
    prev = cur;
  }
  return prev[got.length] / exp.length;
}

/**
 * Nearest-rank percentile; p in 0–100. Empty or all-non-numeric samples → null
 * (T-4a-3 pins p50/p95 on known samples).
 * @param {unknown[]} samples
 * @param {number} p
 * @returns {number|null}
 */
export function percentile(samples, p) {
  if (!Array.isArray(samples)) return null;
  const nums = samples
    .filter((s) => typeof s === 'number' && Number.isFinite(s))
    .sort((a, b) => a - b);
  if (nums.length === 0) return null;
  const rank = Math.ceil((p / 100) * nums.length);
  return nums[Math.min(nums.length - 1, Math.max(0, rank - 1))];
}

/**
 * Decision 6's ordered go/no-go cascade — first match wins, total by
 * construction. Latency notes ride alongside and never change the verdict;
 * force-end frequency is recorded (in the rollup), never a verdict input.
 * @param {object} metrics rollup-shaped: { supported, allRunsErrored,
 *   wordMatch, errorRate, finalP95Ms, forceEnds, userStops }. forceEnds and
 *   userStops are echoed for the record and deliberately ignored here.
 * @returns {{ verdict: 'unsupported'|'no-go'|'go'|'conditional-go',
 *   notes: string[], mandatoryNotice: boolean }}
 */
export function classifyGoNoGo(metrics) {
  const m = metrics ?? {};
  const notes = [];
  let verdict;
  let mandatoryNotice = false;
  if (m.supported === false || m.allRunsErrored === true) {
    verdict = 'unsupported';
    mandatoryNotice = true;
    notes.push('typed-fallback-confirmed', 'mandatory-honest-notice');
  } else {
    const wordMatchValue = typeof m.wordMatch === 'number' ? m.wordMatch : 0;
    const errorRateValue = typeof m.errorRate === 'number' ? m.errorRate : 0;
    if (typeof m.wordMatch !== 'number') {
      notes.push('corpus-yielded-no-usable-run');
    }
    if (wordMatchValue < WORD_MATCH_FLOOR) {
      verdict = 'no-go';
      mandatoryNotice = true;
      notes.push('typed-primary', 'mandatory-honest-notice');
    } else if (wordMatchValue >= WORD_MATCH_GO && errorRateValue < SYSTEMATIC_ERROR_RATE) {
      verdict = 'go';
    } else {
      verdict = 'conditional-go';
      notes.push('review-before-send-must-be-meaningfully-default', 'honest-labeling-required');
    }
  }
  const p95 = typeof m.finalP95Ms === 'number' ? m.finalP95Ms : null;
  if (p95 !== null) {
    if (p95 > STT_FINAL_P95_TARGET_MS) notes.push('slow-recognizer');
    if (p95 > STT_FINAL_P95_RISK_MS) notes.push('s3-budget-at-risk');
  }
  return { verdict, notes, mandatoryNotice };
}

function isNonEmptyString(value) {
  return typeof value === 'string' && value.length > 0;
}

function ensureSttGroup(map, rec) {
  const key = `${rec.browser}|${rec.lang}`;
  if (!map[key]) {
    map[key] = {
      n: 0,
      wordMatch: null,
      errorRate: null,
      countingErrors: 0,
      userStops: 0,
      forceEnds: 0,
      speechEndMissing: 0,
      speechStartFired: 0,
      spacingErrorCount: 0,
      allRunsErrored: false,
      _unsupportedClassErrors: 0,
      _matchSum: 0,
      _matchCount: 0,
      _latencies: [],
    };
  }
  return map[key];
}

function ensureTtsGroup(map, rec) {
  const key = `${rec.browser}|${rec.lang}`;
  if (!map[key]) {
    map[key] = {
      n: 0,
      voiceCount: 0,
      audibleVoices: 0,
      rateHonoredRecords: 0,
      onsetP50Ms: null,
      onsetSlow: false,
      verdict: 'present-but-silent',
      _voices: new Set(),
      _audibleVoices: new Set(),
      _onsets: [],
    };
  }
  return map[key];
}

function summarizeStt(out, rec, index) {
  const missing = ['browser', 'lang', 'phraseId'].filter((f) => !isNonEmptyString(rec[f]));
  if (missing.length > 0 || !rec.timings || typeof rec.timings !== 'object') {
    const reason =
      missing.length > 0 ? `missing field: ${missing.join(', ')}` : 'missing field: timings';
    out.malformed.push({ index, reason, record: rec });
    return;
  }
  const g = ensureSttGroup(out.stt, rec);
  g.n += 1;
  const userStopped = rec.userStopped === true;
  const errored = typeof rec.error === 'string' && rec.error !== '';
  if (userStopped) {
    g.userStops += 1;
  } else if (errored) {
    g.countingErrors += 1;
    if (UNSUPPORTED_ERROR_CLASSES.has(rec.error)) g._unsupportedClassErrors += 1;
  } else {
    if (typeof rec.wordMatch === 'number' && Number.isFinite(rec.wordMatch)) {
      g._matchSum += rec.wordMatch;
      g._matchCount += 1;
    }
  }
  if (rec.forceEnded === true) g.forceEnds += 1;
  if (!userStopped && (rec.timings.speechEndMs === undefined || rec.timings.speechEndMs === null)) {
    g.speechEndMissing += 1;
  }
  const events = Array.isArray(rec.events) ? rec.events : [];
  if (events.some((e) => e && e.name === 'speechstart')) g.speechStartFired += 1;
  const latency = rec.timings.sttFinalLatencyMs;
  if (typeof latency === 'number' && Number.isFinite(latency)) g._latencies.push(latency);
  if (typeof rec.spacingErrors === 'number') g.spacingErrorCount += rec.spacingErrors;
}

function summarizeTts(out, rec, index) {
  const missing = ['browser', 'lang', 'voiceName'].filter((f) => !isNonEmptyString(rec[f]));
  if (missing.length > 0 || typeof rec.rate !== 'number' || !Number.isFinite(rec.rate)) {
    const reason =
      missing.length > 0 ? `missing field: ${missing.join(', ')}` : 'missing field: rate';
    out.malformed.push({ index, reason, record: rec });
    return;
  }
  const g = ensureTtsGroup(out.tts, rec);
  g.n += 1;
  g._voices.add(rec.voiceName);
  if (rec.audible === true) g._audibleVoices.add(rec.voiceName);
  if (rec.rateHonored === true) g.rateHonoredRecords += 1;
  if (typeof rec.onstartMs === 'number' && Number.isFinite(rec.onstartMs)) {
    g._onsets.push(rec.onstartMs);
  }
}

/**
 * Per-language/per-browser rollup of exported result records (the V-4a-1
 * artifact). STT records (no `kind`) group under `"browser|lang"`; TTS records
 * (`kind: 'tts'`) group the same way. Malformed records are reported under
 * `malformed` with index + reason — never dropped silently (T-4a-5).
 *
 * Error-rate math (decision 6): countingErrors = records with a non-null error
 * that are not learner-initiated stops; denominator = n − userStops (learner
 * stops excluded from numerator and denominator, reported as a count).
 * no-speech on an attempted phrase counts (the V-4a-1 protocol always expects
 * speech). Latency stats use finite sttFinalLatencyMs; records with a missing
 * speechend are excluded from them and counted as speechEndMissing (T-4a-3).
 *
 * TTS verdicts (decision 9): usable (≥ 1 audible voice) / present-but-silent
 * (voices listed, none audible) / absent — absent is derived for (browser,
 * lang) pairs seen in STT records with no TTS records (the procedure runs TTS
 * per language per browser; an empty es-/ko-prefixed inventory yields no records).
 *
 * @param {object[]} records
 * @returns {{ stt: object, tts: object, malformed: object[] }}
 */
export function summarize(records) {
  const out = { stt: {}, tts: {}, malformed: [] };
  if (!Array.isArray(records)) {
    out.malformed.push({ index: -1, reason: 'records is not an array', record: records });
    return out;
  }
  records.forEach((rec, index) => {
    if (!rec || typeof rec !== 'object' || Array.isArray(rec)) {
      out.malformed.push({ index, reason: 'record is not an object', record: rec });
      return;
    }
    if (rec.kind === 'tts') {
      summarizeTts(out, rec, index);
      return;
    }
    summarizeStt(out, rec, index);
  });
  // Finalize STT rollups (strip internal accumulators).
  for (const g of Object.values(out.stt)) {
    g.wordMatch = g._matchCount > 0 ? g._matchSum / g._matchCount : null;
    const denom = g.n - g.userStops;
    g.errorRate = denom > 0 ? g.countingErrors / denom : null;
    g.finalP50Ms = percentile(g._latencies, 50);
    g.finalP95Ms = percentile(g._latencies, 95);
    // allRunsErrored (decision 6 step 1): every attempt errored with an
    // unsupported-class error (service-not-allowed / language-not-supported /
    // network / audio-capture). User stops and clean records break it.
    g.allRunsErrored = g.n > 0 && g._unsupportedClassErrors === g.n;
    delete g._matchSum;
    delete g._matchCount;
    delete g._latencies;
    delete g._unsupportedClassErrors;
  }
  // Finalize TTS rollups (strip internal accumulators, derive verdicts).
  for (const g of Object.values(out.tts)) {
    g.voiceCount = g._voices.size;
    g.audibleVoices = g._audibleVoices.size;
    g.onsetP50Ms = percentile(g._onsets, 50);
    g.onsetSlow = g.onsetP50Ms !== null && g.onsetP50Ms > TTS_ONSET_P50_TARGET_MS;
    g.verdict = g.audibleVoices > 0 ? 'usable' : 'present-but-silent';
    delete g._voices;
    delete g._audibleVoices;
    delete g._onsets;
  }
  // Derive 'absent' TTS verdicts for pairs seen in STT but never spoken.
  for (const key of Object.keys(out.stt)) {
    if (!out.tts[key]) {
      out.tts[key] = {
        n: 0,
        voiceCount: 0,
        audibleVoices: 0,
        rateHonoredRecords: 0,
        onsetP50Ms: null,
        onsetSlow: false,
        verdict: 'absent',
      };
    }
  }
  return out;
}
