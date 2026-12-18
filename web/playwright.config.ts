import { defineConfig } from '@playwright/test';

const executablePath = process.env.WG_CHROMIUM;
export default defineConfig({
  testDir: './tests',
  testMatch: '**/*.spec.ts',
  timeout: 45_000,
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5174',
    viewport: { width: 1440, height: 940 },
    launchOptions: {
      executablePath,
      args: process.env.WG_SOFTWARE_GL === '1'
        ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : [],
    },
  },
  webServer: {
    command: 'npm run preview -- --host 127.0.0.1 --port 5174 --strictPort',
    url: 'http://127.0.0.1:5174/simulation-lab',
    reuseExistingServer: false,
  },
});
