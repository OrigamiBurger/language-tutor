import { EmptyState } from './EmptyState';

export interface PlaceholderScreenProps {
  title: string;
  hint: string;
}

/**
 * Every placeholder route renders this (slice doc decision 14: copy is
 * product-honest and phase-aware — names the screen and the incoming
 * feature; replaced slice by slice).
 */
export function PlaceholderScreen({ title, hint }: PlaceholderScreenProps) {
  return <EmptyState title={title} hint={hint} />;
}
