import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  test: {
    // 0d completes 0a's deferral: jsdom + Testing Library for all frontend tests.
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    // 1f: the Playwright specs live under e2e/ and run via `make e2e`
    // (decision 7 — outside vitest and `make check`).
    exclude: ['**/node_modules/**', '**/dist/**', 'e2e/**'],
  },
});
