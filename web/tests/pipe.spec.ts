import { expect, test } from '@playwright/test';

test('loads the production GLB and switches inspection modes and overlays', async ({ page }) => {
  test.setTimeout(120000);
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/simulation-lab');
  await expect(page.getByRole('heading', { name: 'Pipeline inspection' })).toBeVisible();
  const stage = page.getByTestId('pipe-stage');
  await expect.poll(() => stage.getAttribute('data-renderer'), { timeout: 20000 }).toBeTruthy();
  await expect(stage.locator('canvas')).toBeVisible();
  await page.getByLabel('Inspection view').selectOption('transparent');
  await expect(page.getByLabel('Inspection view')).toHaveValue('transparent');
  await page.getByLabel('Inspection view').selectOption('cross-section');
  await expect(page.getByText('Bore section')).toBeVisible();
  await page.getByRole('button', { name: 'Ice', exact: true }).click();
  await expect(page.getByText('Illustrative ice distribution', { exact: false })).toBeVisible();
  await page.getByLabel('Inspection view').selectOption('cutaway');
  const area = await stage.locator('canvas').boundingBox();
  expect(area).toBeTruthy();
  if (area) {
    await page.mouse.move(area.x + area.width / 2, area.y + area.height / 2);
    await page.mouse.down();
    await page.mouse.move(area.x + area.width / 2 + 75, area.y + area.height / 2 + 22, { steps: 6 });
    await page.mouse.up();
    await page.mouse.wheel(0, -120);
  }
  await page.getByRole('button', { name: 'Reset view' }).click();
  await expect.poll(() => stage.getAttribute('data-draw-calls')).toBeTruthy();
  expect(errors).toEqual([]);
});

test('synchronizes checkpoints and playback without operational requests', async ({ page }) => {
  const writes: string[] = [];
  page.on('request', (request) => {
    if (request.method() !== 'GET' && request.method() !== 'HEAD') writes.push(request.url());
  });
  await page.goto('/simulation-lab');
  const time = page.getByTestId('clock');
  const state = page.getByTestId('pipe-condition');
  await expect(time).toHaveText('1:00 / 2:00');
  await expect(state).toHaveText('Partial freeze');
  await page.getByRole('button', { name: /1:30 Restricted flow/ }).click();
  await expect(time).toHaveText('1:30 / 2:00');
  await expect(page.getByRole('definition').first()).toHaveText('0 m³/h');
  await page.getByLabel('Playback speed').selectOption('4');
  await page.getByRole('button', { name: 'Play scenario' }).click();
  await expect(time).not.toHaveText('1:30 / 2:00');
  await page.getByRole('button', { name: 'Pause playback' }).click();
  const paused = await time.textContent();
  await expect.poll(async () => time.textContent(), { timeout: 600 }).toBe(paused);
  await page.getByLabel('Scenario', { exact: true }).selectOption('sensor-dropout');
  await expect(state).toHaveText('Signal unavailable');
  await expect(page.getByRole('definition').first()).toHaveText('Unavailable');
  await expect(page.getByRole('region', { name: 'Gas flow chart' })).toBeVisible();
  expect(writes).toEqual([]);
});

test('mobile layout remains usable and stays within the viewport', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  await page.goto('http://127.0.0.1:5174/simulation-lab');
  await expect.poll(() => page.getByTestId('pipe-stage').getAttribute('data-renderer'), { timeout: 20000 }).toBeTruthy();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole('button', { name: /0:30 Condensation/ }).tap();
  await expect(page.getByTestId('pipe-condition')).toHaveText('Condensation');
  await context.close();
});

test('retains scenario controls and readings without WebGL', async ({ page }) => {
  await page.addInitScript(() => {
    const native = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type: string, ...args: unknown[]) {
      if (type.startsWith('webgl')) return null;
      return Reflect.apply(native, this, [type, ...args]);
    } as typeof native;
  });
  await page.goto('/simulation-lab');
  await expect(page.getByText(/WebGL 2 is unavailable/)).toBeVisible();
  await page.getByRole('button', { name: /2:00 Recovery/ }).click();
  await expect(page.getByTestId('pipe-condition')).toHaveText('Recovery');
  await expect(page.getByRole('definition').first()).toHaveText('67 m³/h');
});
