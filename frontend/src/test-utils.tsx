import { act, render } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import { createMemoryHistory, createRouter, RouterProvider } from '@tanstack/react-router';
import { vi } from 'vitest';
import { queryClient } from './api/queryClient';
import { AppearanceProvider } from './appearance/AppearanceProvider';
import { routeTree } from './routes/routeTree';

/**
 * Render the real app (shell + providers + route tree) at `path`.
 * Async: the router's initial match resolves on a microtask, so callers
 * must await before asserting (observed during 0d implementation).
 */
export async function renderApp(path: string) {
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  const utils = render(
    <AppearanceProvider>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </AppearanceProvider>,
  );
  await act(async () => {});
  return { ...utils, router };
}

/**
 * jsdom has no matchMedia (AppearanceProvider optional-chains it —
 * failure-mode row); tests mock it to drive the system theme.
 */
export function mockMatchMedia(prefersDark: boolean): void {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    configurable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: prefersDark,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}
