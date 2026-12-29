import { mergeConfig, defineConfig } from 'vitest/config';
import viteConfig from './vite.config';

// Extends the shared Vite config (React plugin, base settings) with the
// Vitest environment used for the frontend component/page tests.
export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
      css: false,
      // Recharts/ResponsiveContainer need no special globals; keep output tidy.
      silent: false,
    },
  }),
);
