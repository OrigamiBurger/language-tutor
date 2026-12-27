import { createRootRoute, createRoute } from '@tanstack/react-router';
import { AppShell } from '../app/AppShell';
import { NotFound } from '../app/NotFound';
import { PlaceholderScreen } from '../app/PlaceholderScreen';
import { SettingsPage } from '../settings/SettingsPage';

/**
 * Code-based route tree (slice doc decisions 1/2): the 13 screens of
 * requirements §5 as placeholders (screen 2 is a modal owned by 1c, not a
 * path) plus the root's no-match component. T-0d-1 pins this exact set;
 * later slices swap placeholder components, never paths.
 */
const rootRoute = createRootRoute({
  component: AppShell,
  notFoundComponent: NotFound,
});

function placeholder(title: string, hint: string) {
  return function PlaceholderRoute() {
    return <PlaceholderScreen title={title} hint={hint} />;
  };
}

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: placeholder('Home', 'Your learning hub — chat sessions arrive with Phase 1.'),
});

const chatRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/chat/$sessionId',
  component: placeholder('Chat session', 'Chat arrives with Phase 1.'),
});

const voiceRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/voice/$sessionId',
  component: placeholder('Voice session', 'Voice arrives with Phase 4.'),
});

const quizRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/quiz/$quizId',
  component: placeholder('Quiz session', 'Quizzes arrive with Phase 3.'),
});

const decksRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/decks',
  component: placeholder('Decks', 'Flashcard decks arrive with Phase 3.'),
});

const deckRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/decks/$deckId',
  component: placeholder('Deck review', 'Deck review arrives with Phase 3.'),
});

const lessonRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/lessons/$lessonId',
  component: placeholder('Lesson', 'Lessons arrive with Phase 5.'),
});

const booksRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/books',
  component: placeholder('Textbook library', 'Book import arrives with Phase 2.'),
});

const bookRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/books/$bookId',
  component: placeholder('Book viewer', 'Book capture arrives with Phase 2.'),
});

const historyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/history',
  component: placeholder('History', 'Session history arrives with Phase 1.'),
});

const progressRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/progress',
  component: placeholder('Progress', 'Progress tracking arrives with Phase 3.'),
});

const profileRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/profile',
  component: placeholder('Profile & memory', 'Profile and memory arrive with Phase 5.'),
});

// Slice 0e: the settings screen skeleton (decision 9) — the path is 0d's
// and stays; the placeholder component is swapped, never the path.
const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/settings',
  component: SettingsPage,
});

export const routeTree = rootRoute.addChildren([
  homeRoute,
  chatRoute,
  voiceRoute,
  quizRoute,
  decksRoute,
  deckRoute,
  lessonRoute,
  booksRoute,
  bookRoute,
  historyRoute,
  progressRoute,
  profileRoute,
  settingsRoute,
]);
