import { expect, test, type Page } from '@playwright/test';
import path from 'node:path';
import { contextFor, labLink, selectionProps } from '../src/operator/twinContext';

const evidence = process.env.WG_EVIDENCE;
async function onboard(page: Page) {
  await page.route('https://api.open-meteo.com/**', route => route.fulfill({
    json: {daily: {temperature_2m_min: [-15], wind_speed_10m_max: [3]}}
  }));
  await page.goto('/');
  await page.getByText('Get Started').click();
  await page.getByRole('button', {name:'Winnipeg'}).click();
  await page.getByText('Next: your pipes').click();
  await page.getByText('Continue to login').click();
  await page.getByRole('button', {name:'Login'}).click();
  await expect(page.getByRole('heading', {name:'Facility overview'})).toBeVisible();
  await expect(page.locator('.gas-panel').getByText('Dry methane')).toBeVisible();
  await expect(page.locator('.trend svg')).toBeVisible();
  await expect(page.locator('.scene')).toHaveCount(0);
  await expect(page.locator('.queue')).toContainText('Notifications');
}

for (const mobile of [false, true]) {
  const size = mobile ? 'mobile' : 'desktop';
  test(`operator ${size}: underground view, assets, acknowledgement and review`, async ({page}) => {
    test.setTimeout(110000);
    page.on('pageerror', error => console.log('Page error', error.message));
    page.on('console', msg => {
      if (msg.type() === 'error') console.log(msg.text().slice(0, 245));
    });
    if (mobile) {
      await page.setViewportSize({width:390,height:844});
      await page.emulateMedia({reducedMotion:'reduce'});
    }
    await onboard(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    if (evidence) await page.screenshot({path:path.join(evidence, `overview-${size}.png`), fullPage:true});
    await page.getByRole('button', {name:'View Simulation'}).click();
    // Integration: the accepted 2.3D DigitalTwin now replaces the FacilityViewport preview.
    await expect(page.locator('.embedded-twin')).toBeVisible({timeout:30000});
    await expect(page.locator('.embedded-twin').getByRole('button', {name:'Cutaway'})).toBeVisible({timeout:30000});
    await expect(page.locator('.embedded-twin')).toContainText('Gas header', {timeout:20000});
    // Workspace separation: monitoring replay is folded away while the engineering twin is open.
    await expect(page.locator('.inspect')).toBeHidden();
    await expect(page.locator('.twin-context')).toContainText('Component simulation');
    await page.locator('.monitoring-fold summary').click();
    await expect(page.locator('.inspect')).toContainText('-180 Pa');
    await expect(page.locator('.inspect')).toContainText('Monitoring replay');
    await page.waitForTimeout(900);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    if (evidence) await page.screenshot({path: path.join(evidence, size+'.png'), fullPage:true});
    const selector = page.locator('.inspect').getByLabel('Selected asset');
    await selector.selectOption('branch-a');
    await expect(page.locator('.inspect')).toContainText('45 %');
    await expect(page.locator('.embedded-twin')).toContainText('Branch A', {timeout:20000});
    await expect(page.locator('.inspect a')).toHaveAttribute('href','/simulation-lab?facility=demo-landfill&asset=branch-a');
    await page.getByRole('button', {name:'Back to Dashboard'}).click();
    await expect(page.locator('.scene')).toHaveCount(0);
    await expect(page.getByText('Asset inspector · Branch A')).toBeVisible();
    await page.getByRole('button', {name:'View Simulation'}).click();
    await expect(selector).toHaveValue('branch-a');
    await expect(page.locator('.inspect')).toBeHidden();
    await page.locator('.monitoring-fold summary').click();
    await selector.selectOption('branch-b');
    await expect(page.locator('.inspect')).toContainText('Unavailable');
    await page.getByText('Missing wall temperature').first().click();
    await expect(page.locator('.record')).toContainText('Only demo-thermal-B');
    await page.getByText('Header pressure change').first().click();
    await page.getByText('Acknowledge locally').click();
    await page.getByLabel('Local inspection or maintenance note').fill('Synthetic inspection');
    await page.getByRole('button', {name:'Inspect header in simulation'}).click();
    await expect(page.locator('.twin-context')).toContainText('case-1 · header');
    await expect(page.locator('.embedded-twin')).toContainText('Gas header', {timeout:20000});
    await page.locator('.monitoring-fold summary').click();
    await selector.selectOption('branch-b');
    await page.getByRole('button', {name:'Back to Incident'}).click();
    await expect(selector).toHaveValue('header');
    await expect(page.getByLabel('Local inspection or maintenance note')).toHaveValue('Synthetic inspection');
    await page.getByText('Record note').click();
    await page.getByText('Review recovery evidence').click();
    await page.getByText('Replay synthetic review').click();
    await expect(page.locator('.record')).toContainText('READY FOR REVIEW');
    await expect(page.locator('.record')).toContainText('Human verification pending');
    await expect(page.locator('.inspect')).toContainText('-300 Pa');
    await page.getByRole('button', {name:'View Simulation'}).click();
    await page.getByRole('button', {name:'Back to Recovery'}).click();
    await expect(page.locator('.record')).toContainText('Human verification pending');
    if (mobile) await page.getByRole('button', {name:'Menu'}).click();
    await page.getByRole('button', {name:'Overview'}).click();
    await expect(page.locator('.sector-panel')).toContainText('33.3%');
    await expect(page.locator('.pressure-panel')).toContainText('-300');
  });
}
test('monitoring without WebGL', async ({page}) => {
  await page.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type: string, ...args: unknown[]) {
      return type.startsWith('webgl') ? null : Reflect.apply(get, this, [type, ...args]);
    } as typeof get;
  });
  await onboard(page);
  await page.getByRole('button', {name:'View Simulation'}).click();
  await expect(page.getByText('3D view unavailable')).toBeVisible();
  await page.locator('.monitoring-fold summary').click();
  await page.getByLabel('Selected asset').selectOption('trap-a');
  await expect(page.locator('.inspect')).toContainText('OFF');
});

test('incident selection uses simulation-relative seconds, preserves zero and rejects cross-asset IDs', () => {
  const item = {asset:'header', id:'case-1', scenarioId:'Cold snap', simulationTimestampS:0};
  const context = contextFor('demo-landfill', 'header', item);
  expect(selectionProps(context)).toEqual({
    selectedAssetId:'header', selectedIncidentId:'case-1', scenario:'Cold snap',
    playback:{timestampS:0, playing:false, speed:240}
  });
  expect(labLink(context)).toContain('incident=case-1&scenario=Cold+snap&timestampS=0');
  expect(() => contextFor('demo-landfill', 'branch-b', item)).toThrow();
  const unbound = contextFor('demo-landfill', 'header', {asset:'header', id:'case-1'});
  expect(selectionProps(unbound)).not.toHaveProperty('playback');
  expect(selectionProps({...context,scenarioId:'unknown'})).not.toHaveProperty('scenario');
});
