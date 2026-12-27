import { describe, expect, it } from 'vitest';

import { APP_NAME } from './app/meta';

// T-0a-3: vitest + tsconfig wiring — the frontend leg of the Phase 0 exit check.
describe('app name constant', () => {
  it('is the tutor app', () => {
    expect(APP_NAME).toBe('Tutor');
  });
});
