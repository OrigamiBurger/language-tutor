import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

// jsdom doesn't implement scrollTo; the router calls it on every match.
window.scrollTo = () => {};

afterEach(() => {
  cleanup();
  // 0d: appearance lives in localStorage + documentElement — reset between tests.
  localStorage.clear();
  document.documentElement.style.fontSize = '';
  document.documentElement.classList.remove('tutor-reduced-motion');
});
