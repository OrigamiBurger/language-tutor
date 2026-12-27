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
    // 1c decision 15 retired the DEV-only demo route with the chat UI, so
    // 0f decision 8's pin amendment retires with it: the expected set is
    // the 13 production paths in both environments again.
    const paths = collectPaths(routeTree as unknown as FlatRoute);
    expect(paths).toHaveLength(PLAN_PATHS.length);
    expect([...paths].sort()).toEqual([...PLAN_PATHS].sort());
    // 14th entry: the root route's no-match component (route map table).
    const options = (routeTree as unknown as { options: Record<string, unknown> }).options;
    expect(options.notFoundComponent).toBeDefined();
  });

  it('test_dev_route_and_demo_endpoint_removed', () => {
    // T-1c-13 (decision 15 / 0f's removal clause): the flattened tree is the
    // 13 paths + no-match with `/dev/stream` gone in every environment. The
    // backend leg — POST /api/llm/stream hitting 0b's enveloped catch-all 404
    // — is structural: the demo view/URL wiring is deleted (llm/urls.py and
    // llm/views.py removed, config/urls.py no longer includes them) and the
    // catch-all is pinned by T-0b-3 (recorded in the slice doc).
    const paths = collectPaths(routeTree as unknown as FlatRoute);
    expect(paths).not.toContain('/dev/stream');
    expect(paths).toHaveLength(PLAN_PATHS.length);
    expect([...paths].sort()).toEqual([...PLAN_PATHS].sort());
    const options = (routeTree as unknown as { options: Record<string, unknown> }).options;
    expect(options.notFoundComponent).toBeDefined();
  });
});
