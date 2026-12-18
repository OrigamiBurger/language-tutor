import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  test: {
    // 0a runs environment: node; jsdom + Testing Library arrive with 0d (slice doc §5.4).
    environment: 'node',
  },
});
