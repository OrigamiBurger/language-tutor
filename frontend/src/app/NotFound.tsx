import { Link } from '@tanstack/react-router';
import { Button } from '@mui/material';
import { EmptyState } from './EmptyState';

/**
 * No-match guidance (failure-mode row: never a blank page) — rendered as the
 * root route's notFoundComponent (slice doc route map).
 */
export function NotFound() {
  return (
    <EmptyState
      title="Page not found"
      hint="That address doesn't match any page."
      action={
        <Button component={Link} to="/" variant="outlined">
          Go to Home
        </Button>
      }
    />
  );
}
