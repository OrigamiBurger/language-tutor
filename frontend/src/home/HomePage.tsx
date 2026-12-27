/**
 * Minimal Home (1c decision 1): "Ask a question" opens the new-session
 * sheet (screen 2, owned by 1c); guidance names the incoming features
 * (0d decision 14's copy pattern). 1e decision 8 added the Recent sessions
 * card (top 5 by updated_at, time-ordered); streaks/due cards land with
 * 3f/5c.
 */

import { useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { Box, Button, Typography } from '@mui/material';

import { NewSessionSheet } from '../chat/NewSessionSheet';
import { RecentSessionsCard } from './RecentSessionsCard';

export function HomePage() {
  const navigate = useNavigate();
  const [sheetOpen, setSheetOpen] = useState(false);

  return (
    <Box data-testid="home-page" sx={{ display: 'grid', gap: 2, maxWidth: 720 }}>
      <Typography component="h1" variant="h4">
        Home
      </Typography>
      <Typography>
        Ask a question to start a chat session. Streaks and due cards arrive with later phases.
      </Typography>
      <Box>
        <Button variant="contained" onClick={() => setSheetOpen(true)} data-testid="ask-question">
          Ask a question
        </Button>
      </Box>
      <RecentSessionsCard />
      <NewSessionSheet
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        onCreated={(id) => {
          setSheetOpen(false);
          void navigate({ to: '/chat/$sessionId', params: { sessionId: String(id) } });
        }}
      />
    </Box>
  );
}
