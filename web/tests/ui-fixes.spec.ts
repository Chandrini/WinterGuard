import { expect, test, type Page } from '@playwright/test';

// Windows browser-testing findings (point 6). Monitoring replay, component simulation and
// historical observation must stay distinguishable; hidden labels must stay hidden in both hosts.
// The onboarding globe is WebGL-heavy; on slower Windows GPUs a full run took ~45 s per test.
test.describe.configure({timeout: 120_000});

const visibleTags = (page: Page, scope: string) => page.evaluate(s =>
  [...document.querySelectorAll(s + ' .site-tag')].filter(e => (e as HTMLElement).offsetParent !== null).length, scope);

async function login(page: Page) {
  await page.route('https://api.open-meteo.com/**', route => route.fulfill({
    json: {daily: {temperature_2m_min: [-15], wind_speed_10m_max: [3]}}
  }));
  await page.goto('/');
  await page.getByText('Get Started').click();
  await page.getByRole('button', {name:'Winnipeg'}).click();
  await expect(page.locator('.globe')).toHaveAttribute('data-view', '49.9,-97.1', {timeout:30000});
  await page.getByText('Next: your pipes').click();
  await page.getByText('Continue to login').click();
  await page.getByRole('button', {name:'Login'}).click();
  await expect(page.getByRole('heading', {name:'Facility overview'})).toBeVisible();
}

test('labels toggle hides equipment tags in the standalone twin', async ({page}) => {
  await page.goto('/simulation-lab/landfill?facility=demo-landfill&asset=branch-b');
  await expect(page.locator('.site-tag').first()).toBeVisible({timeout:30000});
  await page.getByRole('button', {name:'Labels'}).click();
  await expect(page.getByRole('button', {name:'Labels'})).toHaveAttribute('aria-pressed', 'false');
  expect(await visibleTags(page, '.site')).toBe(0);
  await page.getByRole('button', {name:'Labels'}).click();
  await expect(page.locator('.site-tag').first()).toBeVisible();
});

test('globe turns to the chosen place, including a repeat pick after dragging away', async ({page}) => {
  // Four globe turns plus a drag. On a Windows machine whose headless Chromium renders WebGL slowly this needed
  // more than 120 s (20 Dec run). Only the waiting time is longer; every assertion is unchanged.
  test.setTimeout(240_000);
  await page.route('https://api.open-meteo.com/**', route => route.fulfill({
    json: {daily: {temperature_2m_min: [-15], wind_speed_10m_max: [3]}}
  }));
  await page.goto('/');
  await page.getByText('Get Started').click();
  await page.getByRole('button', {name:'Harbin'}).click();
  await expect(page.locator('.globe')).toHaveAttribute('data-view', '45.8,126.5', {timeout:30000});
  await page.getByRole('button', {name:'Anchorage'}).click();
  await expect(page.locator('.globe')).toHaveAttribute('data-view', '61.2,-149.9', {timeout:30000});
  const box = (await page.locator('.globe canvas').boundingBox())!;
  await page.mouse.move(box.x + box.width * .7, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * .9, box.y + box.height / 2, {steps:2});
  await page.mouse.up();
  await expect(page.locator('.globe')).not.toHaveAttribute('data-view', '61.2,-149.9', {timeout:20000});
  await page.getByRole('button', {name:'Anchorage'}).click();
  await expect(page.locator('.globe')).toHaveAttribute('data-view', '61.2,-149.9', {timeout:30000});
});

test('engineering workspace: labels, full width, no duplicate monitoring readings, no nested scroll', async ({page}) => {
  await login(page);
  await page.getByRole('button', {name:'View Simulation'}).click();
  const twin = page.locator('.embedded-twin');
  await expect(twin.locator('.site-tag').first()).toBeVisible({timeout:30000});
  await twin.getByRole('button', {name:'Labels'}).click();
  expect(await visibleTags(page, '.embedded-twin')).toBe(0);
  // Monitoring replay folds away; the twin takes the whole workspace width.
  await expect(page.locator('.inspect')).toBeHidden();
  const widths = await page.evaluate(() => ({
    twin: document.querySelector('.embedded-twin')!.getBoundingClientRect().width,
    space: document.querySelector('.workspace')!.getBoundingClientRect().width}));
  expect(widths.twin).toBeGreaterThan(widths.space - 4);
  expect(await page.evaluate(() => {
    const el = document.querySelector('.embedded-twin') as HTMLElement;
    return getComputedStyle(el).overflowY === 'visible' && document.documentElement.scrollWidth <= innerWidth;
  })).toBe(true);
  await expect(page.locator('.twin-context')).toContainText('simulated, not monitoring readings');
  await page.locator('.monitoring-fold summary').click();
  await expect(page.locator('.inspect')).toContainText('Monitoring replay');
  await expect(page.locator('.inspect')).toContainText('never filled from the simulation');
});

test('dashboard inspector is collapsible, link text is current and missing readings stay unavailable', async ({page}) => {
  await login(page);
  await page.getByRole('button', {name:'Active incidents'}).first().click();
  await page.getByText('Missing wall temperature').first().click();
  await expect(page.locator('.inspect')).toContainText('Unavailable');
  await expect(page.getByText('automatic focus is not connected')).toHaveCount(0);
  await expect(page.locator('.inspect')).toContainText('Opens the separate synthetic lab focused on Branch B');
  await expect(page.locator('.inspect a')).toHaveAttribute('href', /asset=branch-b/);
  await page.locator('.side-fold > summary').click();
  await expect(page.locator('.inspect')).toBeHidden();
  await expect(page.locator('.workspace')).toHaveClass(/inspector-collapsed/);
  await page.locator('.side-fold > summary').click();
  await expect(page.locator('.inspect')).toBeVisible();
});
