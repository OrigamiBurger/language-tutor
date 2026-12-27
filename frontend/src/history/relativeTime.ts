/**
 * Relative "last activity" formatting (slice 1e): Intl.RelativeTimeFormat
 * with the largest fitting unit; sub-minute collapses to "now". `now` is
 * injectable so tests are deterministic. Pure — no network, no store.
 */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';
  const diffSeconds = Math.round((then - now) / 1000); // negative = past
  const abs = Math.abs(diffSeconds);
  const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
  if (abs < 60) return 'now';
  if (abs < 3_600) return rtf.format(Math.round(diffSeconds / 60), 'minute');
  if (abs < 86_400) return rtf.format(Math.round(diffSeconds / 3_600), 'hour');
  if (abs < 604_800) return rtf.format(Math.round(diffSeconds / 86_400), 'day');
  if (abs < 2_629_800) return rtf.format(Math.round(diffSeconds / 604_800), 'week');
  if (abs < 31_536_000) return rtf.format(Math.round(diffSeconds / 2_629_800), 'month');
  return rtf.format(Math.round(diffSeconds / 31_536_000), 'year');
}
