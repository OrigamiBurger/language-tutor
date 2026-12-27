import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClientProvider } from '@tanstack/react-query';
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from '@tanstack/react-router';
import { queryClient } from '../api/queryClient';
import { AppearanceProvider } from '../appearance/AppearanceProvider';
import { renderApp } from '../test-utils';
import { AppShell } from './AppShell';

/** [rendered URL, expected EmptyState title] for the routed screens that
 *  still render placeholders. 1c swapped `/` (HomePage) and
 *  `/chat/$sessionId` (ChatSessionPage) to live screens; 0e swapped
 *  `/settings` before it; 1e swapped `/history` (HistoryPage); 2b swapped
 *  `/books` (BookLibraryPage) — live screens own their own guidance now.
 *  `/books/$bookId` stays a placeholder until 2c/2d. */
const GUIDANCE_PATHS: ReadonlyArray<readonly [string, string]> = [
  ['/voice/session-1', 'Voice session'],
  ['/quiz/quiz-1', 'Quiz session'],
  ['/decks', 'Decks'],
  ['/decks/deck-1', 'Deck review'],
  ['/lessons/lesson-1', 'Lesson'],
  ['/books/book-1', 'Book viewer'],
  ['/progress', 'Progress'],
  ['/profile', 'Profile & memory'],
  // '/settings' left out: slice 0e replaced its placeholder with the live
  // SettingsPage skeleton (T-0e-11 owns that screen; the path is unchanged).
  // '/books' left out: slice 2b replaced its placeholder with the live
  // BookLibraryPage (T-2b-10 owns that screen; the path is unchanged).
];

describe('app shell', () => {
  it('test_every_route_renders_guidance_not_blank', async () => {
    // G-15 acceptance: visit all screens with no data → guidance, not blank.
    for (const [path, title] of GUIDANCE_PATHS) {
      const { unmount } = await renderApp(path);
      const empty = screen.getByTestId('empty-state');
      expect(empty).toBeInTheDocument();
      expect(empty).toHaveTextContent(title);
      unmount();
    }
    // Unknown path → NotFound guidance with a way home (failure-mode row).
    await renderApp('/definitely-not-a-route');
    expect(screen.getByTestId('empty-state')).toHaveTextContent('Page not found');
    expect(screen.getByRole('link', { name: /go to home/i })).toBeInTheDocument();
  });

  it('test_error_boundary_renders_retry', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
    let renderCount = 0;
    // The throw must be persistent: React 19 renders route components inside
    // a transition, and a one-shot throw gets "recovered" by a synchronous
    // retry before the boundary ever sees it (observed during 0d
    // implementation). A persistent throw reaches the ErrorBoundary.
    function Sabotage() {
      renderCount += 1;
      throw new Error('sabotage');
    }
    const root = createRootRoute({ component: AppShell });
    const boomRoute = createRoute({
      getParentRoute: () => root,
      path: '/boom',
      component: Sabotage,
    });
    const router = createRouter({
      routeTree: root.addChildren([boomRoute]),
      history: createMemoryHistory({ initialEntries: ['/boom'] }),
    });
    render(
      <AppearanceProvider>
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </AppearanceProvider>,
    );
    await screen.findByRole('alert');
    const rendersBeforeRetry = renderCount;
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /try again/i }));
    // Remounted: the route component rendered again (and threw again, so the
    // card is still up — retry re-mounts, it does not suppress).
    expect(renderCount).toBeGreaterThan(rendersBeforeRetry);
    expect(screen.getByRole('alert')).toBeInTheDocument();
    // Console-only logging; zero network (G-1).
    expect(consoleError).toHaveBeenCalled();
    expect(fetchSpy).not.toHaveBeenCalled();
    consoleError.mockRestore();
    vi.unstubAllGlobals();
  });

  it('test_navigation_triggers_no_network', async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
    const { router } = await renderApp('/');
    // 0e amendment (recorded in the slice doc + contracts registry, 0f's
    // T-0d-1 / 5b precedent — the pin's wording changes, its intent does
    // not): the AppBar chip may fire its single on-mount status fetch
    // (decision 4); snapshot it so the pin only judges navigation.
    const afterMount = fetchSpy.mock.calls.length;
    const user = userEvent.setup();
    for (const label of ['Progress', 'Profile & Memory']) {
      await user.click(screen.getByRole('link', { name: label }));
    }
    // '/chat/$sessionId' is a live screen now (1c decision 1 — the chat page
    // fetches its own detail, like /settings above); the inert-navigation
    // pin judges placeholder screens only (0e's T-0d-1 precedent). 1e made
    // /history (HistoryPage) and Home (the Recent sessions card) live too —
    // they fetch their own list data, asserted below like /settings. 2b made
    // /books (BookLibraryPage) live — asserted below the same way.
    await router.navigate({ to: '/voice/$sessionId', params: { sessionId: 's-1' } });
    await router.navigate({ to: '/quiz/$quizId', params: { quizId: 'q-1' } });
    await router.navigate({ to: '/decks/$deckId', params: { deckId: 'd-1' } });
    await router.navigate({ to: '/lessons/$lessonId', params: { lessonId: 'l-1' } });
    await router.navigate({ to: '/books/$bookId', params: { bookId: 'b-1' } });
    // Inert screens: navigation added zero fetches (the pin's intent).
    expect(fetchSpy.mock.calls.length).toBe(afterMount);
    // Live screens (1e): navigating to History or Home fetches the screen's
    // own list data, not navigation overhead.
    await user.click(screen.getByRole('link', { name: 'History' }));
    await vi.waitFor(() => expect(fetchSpy.mock.calls.length).toBeGreaterThan(afterMount));
    const afterHistory = fetchSpy.mock.calls.length;
    await user.click(screen.getByRole('link', { name: 'Home' }));
    await vi.waitFor(() => expect(fetchSpy.mock.calls.length).toBeGreaterThan(afterHistory));
    // /settings is a live screen now (0e decision 9 / T-0e-11) — navigating
    // there fetches the screen's own data, not navigation overhead.
    await user.click(screen.getByRole('link', { name: 'Settings' }));
    await vi.waitFor(() => expect(fetchSpy.mock.calls.length).toBeGreaterThan(afterMount));
    // /books is a live screen now (2b — BookLibraryPage fetches its own
    // list + series data); navigating there is not inert either.
    const afterSettings = fetchSpy.mock.calls.length;
    await user.click(screen.getByRole('link', { name: 'Textbook' }));
    await vi.waitFor(() => expect(fetchSpy.mock.calls.length).toBeGreaterThan(afterSettings));
    vi.unstubAllGlobals();
  });
});
