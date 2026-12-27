import { type ReactNode } from 'react';
import { Box, Typography } from '@mui/material';

export interface EmptyStateProps {
  title: string;
  hint: string;
  action?: ReactNode;
}

/**
 * The reusable G-15 pattern (slice doc UI and state): guidance, never a
 * blank page. Placeholder screens name the incoming feature (decision 14).
 */
export function EmptyState({ title, hint, action }: EmptyStateProps) {
  return (
    <Box data-testid="empty-state" sx={{ p: 4, textAlign: 'center' }}>
      <Typography component="h1" variant="h5" sx={{ mb: 1 }}>
        {title}
      </Typography>
      <Typography sx={{ mb: action ? 2 : 0 }}>{hint}</Typography>
      {action}
    </Box>
  );
}
