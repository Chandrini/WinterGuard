import { chromium } from '@playwright/test';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const url = new URL(process.env.WG_URL ?? 'http://127.0.0.1:5174/simulation-lab');
url.searchParams.set('benchmark', '1');
const output = resolve(process.env.WG_EVIDENCE_DIR ?? './test-results/day1');
const browser = await chromium.launch({
  executablePath: process.env.WG_CHROMIUM,
  headless: process.env.WG_HEADED !== '1',
  args: process.env.WG_SOFTWARE_GL === '1' ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : [],
});
await mkdir(output, { recursive: true });

function percentile(values, fraction) {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.min(values.length - 1, Math.ceil(values.length * fraction) - 1)];
}

try {
  const results = [];
  for (const [name, width, height] of [['desktop', 1440, 940], ['mobile', 390, 844]]) {
    const mobile = name === 'mobile';
    const context = await browser.newContext({
      viewport: { width, height }, deviceScaleFactor: mobile ? 2 : 1, isMobile: mobile, hasTouch: mobile,
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto(url.href);
    const stage = page.getByTestId('pipe-stage');
    await page.waitForSelector('[data-renderer]', { timeout: 30_000 });
    const info = await stage.evaluate((element) => ({ ...element.dataset }));
    const loadMs = await page.evaluate(() => Math.round(performance.now()));
    await page.screenshot({ path: resolve(output, `${name}-cutaway.png`), fullPage: true });

    if (!mobile) {
      for (const view of ['transparent', 'cross-section']) {
        await page.getByLabel('Inspection view').selectOption(view);
        await stage.locator('canvas').waitFor();
        await page.waitForTimeout(350);
        await page.screenshot({ path: resolve(output, `desktop-${view}.png`) });
      }
      await page.getByLabel('Inspection view').selectOption('cutaway');
    }

    await page.getByRole('button', { name: 'Play scenario' }).click();
    const { intervals, backingWidth, backingHeight, elapsedMs, renderCount } = await page.evaluate(async () => {
      const name = 'winterguard:render-frame';
      performance.clearMarks(name);
      const start = performance.now();
      await new Promise((done) => setTimeout(done, 6500));
      const elapsedMs = performance.now() - start;
      const frames = performance.getEntriesByName(name, 'mark');
      const intervals = frames.slice(1).map((frame, index) => frame.startTime - frames[index].startTime);
      const canvas = document.querySelector('[data-testid="pipe-stage"] canvas');
      return { intervals, backingWidth: canvas.width, backingHeight: canvas.height, elapsedMs, renderCount: frames.length };
    });
    if (!intervals.length) throw new Error('No consecutive WebGL frames were recorded.');
    results.push({
      viewport: `${width}×${height}`, backingBuffer: `${backingWidth}×${backingHeight}`, loadMs,
      renderCount, sampleDurationMs: Math.round(elapsedMs), meanFps: +(1000 * renderCount / elapsedMs).toFixed(1),
      p50FrameMs: +percentile(intervals, .50).toFixed(2), p95FrameMs: +percentile(intervals, .95).toFixed(2),
      renderer: info.renderer, drawCalls: Number(info.drawCalls), triangles: Number(info.triangles), pageErrors: errors,
    });
    if (errors.length) throw new Error(errors.join('\n'));
    await context.close();
  }
  const report = { browser: browser.version(), headed: process.env.WG_HEADED === '1', results };
  await writeFile(resolve(output, 'performance.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
} finally {
  await browser.close();
}
