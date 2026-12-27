import { describe, expect, it } from 'vitest';
import { routeTree } from './routeTree';

/** Structural view of a route for the flatten walk (T-0d-1). The declared
 *  `options.path` is the source of truth — the router's initialized `.path`
 *  getter normalizes (leading slash trimmed), which is an internal detail. */
interface FlatRoute {
  options?: { path?: string };
  children?: readonly FlatRoute[];
}

/** The route map table from the slice doc (UI and state) — 13 paths. */
const PLAN_PATHS = [
  '/',
  '/chat/$sessionId',
  '/voice/$sessionId',
  '/quiz/$quizId',
  '/decks',
  '/decks/$deckId',
  '/lessons/$lessonId',
  '/books',
  '/books/$bookId',
  '/history',
  '/progress',
  '/profile',
  '/settings',
] as const;

function collectPaths(route: FlatRoute): string[] {
  const paths: string[] = [];
  for (const child of route.children ?? []) {
    const path = child.options?.path;
    if (typeof path === 'string') paths.push(path);
    paths.push(...collectPaths(child));
  }
  return paths;
}

describe('route tree', () => {
  it('test_route_tree_matches_plan', () => {
    const paths = collectPaths(routeTree as unknown as FlatRoute);
    expect(paths).toHaveLength(PLAN_PATHS.length);
    expect([...paths].sort()).toEqual([...PLAN_PATHS].sort());
    // 14th entry: the root route's no-match component (route map table).
    const options = (routeTree as unknown as { options: Record<string, unknown> }).options;
    expect(options.notFoundComponent).toBeDefined();
  });
});
