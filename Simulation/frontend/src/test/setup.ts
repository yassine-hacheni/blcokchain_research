import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

// @testing-library/react only auto-cleans when the framework exposes a global
// afterEach hook; with vitest globals disabled we register it explicitly so
// each test gets a fresh DOM.
afterEach(() => {
  cleanup();
});
