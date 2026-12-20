import { expect, test, type Page, type Route } from '@playwright/test';
import { readFileSync } from 'node:fs';

// Extreme-weather workflow (user decision, 20 Dec): warning -> duty declaration -> backend forecast
// -> interventions. The backend is mocked here with responses captured from a local LAB run of
// backend-phase-3 @473d377 (tests/fixtures/backend-lab/11-forecast-branch-a.json).
// The onboarding globe is WebGL-heavy; on slower Windows GPUs a full run took ~45 s per test.
test.describe.configure({timeout: 120_000});

const lab = JSON.parse(readFileSync(new URL('./fixtures/backend-lab/11-forecast-branch-a.json', import.meta.url), 'utf8'));
const LAB = '/api/v2/synthetic-regression-v1/';

async function login(page: Page, operator: string) {
  await page.route('https://api.open-meteo.com/**', route => route.fulfill({
    json: {daily: {temperature_2m_min: [-15], wind_speed_10m_max: [3]}}
  }));
  await page.goto('/');
  await page.getByText('Get Started').click();
  await page.getByRole('button', {name:'Winnipeg'}).click();
  await page.getByText('Next: your pipes').click();
  await page.getByText('Continue to login').click();
  await page.locator('select[name=operator]').selectOption(operator);
  await page.getByRole('button', {name:'Login'}).click();
  await expect(page.getByRole('heading', {name:'Facility overview'})).toBeVisible();
}

function backend(page: Page, opts: {refuse?: boolean} = {}) {
  const seen: {method: string; url: string; body: unknown}[] = [];
  let runs = 0;
  let stream = 'PAUSED';
  page.route('**/api/**', async (route: Route) => {
    const req = route.request();
    const url = new URL(req.url()).pathname;
    const body = req.postData() ? JSON.parse(req.postData()!) : undefined;
    seen.push({method: req.method(), url, body});
    if (url === '/api/v1/weather') return route.fulfill({status: body.action === 'declare' ? 201 : 200,
      json: body.action === 'declare' ? {status:'DECLARED', active_event_id: body.event_id} : {status:'CLEARED', active_event_id:null}});
    if (url === LAB + 'parameters') return route.fulfill({json: {sets: [{asset:'branch-a', version:'p1'}]}});
    if (url === LAB + 'runs') {
      runs += 1;
      return route.fulfill({status: 201, json: {id: 'run' + runs, version: 1, state: 'PREPARED', snapshot: 'snap1', replay_of: null}});
    }
    const start = url.match(/runs\/(run\d)\/start$/);
    if (start) return route.fulfill({status: 201, json: {id: start[1], version: 2, state: 'RUNNING', snapshot: 'snap1', replay_of: null}});
    if (/runs\/run\d$/.test(url)) return route.fulfill({json: opts.refuse
      ? {state: 'UNAVAILABLE', result: {status: 'UNAVAILABLE', missing: ['wall', 'synchronized measurements']}}
      : {state: 'COMPLETED', result: {status: 'SIMULATED', series: lab.series}}});
    if (url === LAB + 'streams/0/20') return route.fulfill({json: {items: [{id: 's1', state: stream, version: 1, samples: 20, counts: {}}]}});
    const act = url.match(/streams\/s1\/(resume|pause)$/);
    if (act) { stream = act[1] === 'resume' ? 'RUNNING' : 'PAUSED'; return route.fulfill({status: 201, json: {id: 's1', state: stream, version: 2}}); }
    if (/streams\/s1\/tick$/.test(url)) return route.fulfill({status: 409, json: {code: 'NOT_DUE'}});
    if (url === LAB + 'twin/branch-a') return route.fulfill({json: {diagnostics: {wall: {status: 'HEALTHY'},
      liquid_mass: {status: 'HEALTHY'}, ice_mass: {status: 'SUSPECT', reasons: ['RECOVERING']}, pool_temperature: {status: 'HEALTHY'}}}});
    if (/runs\/run1\/compare\/run2$/.test(url)) return route.fulfill({json: lab.compare});
    if (/runs\/run2\/interventions$/.test(url)) return route.fulfill({json: lab.interventions});
    return route.fulfill({status: 404, json: {code: 'NOT_FOUND'}});
  });
  return seen;
}

test('warning is advisory; only the duty supervisor can declare; monitoring needs no declaration', async ({page}) => {
  const seen = backend(page);
  await login(page, 'demo-gas-A');
  await expect(page.locator('.weather')).toContainText('Potential extreme-weather warning: forecast minimum -15 °C');
  await expect(page.locator('.weather')).toContainText('Advisory only, not a declaration');
  await expect(page.getByRole('button', {name:'Declare extreme weather'})).toHaveCount(0);
  await expect(page.locator('.weather')).toContainText('Only the duty supervisor');
  await expect(page.locator('.summary')).toContainText('Normal mode');
  await page.getByText('Header pressure change').first().click();
  await expect(page.locator('.forecast')).toContainText('Needs an active extreme-weather declaration');
  await page.getByRole('button', {name:'Inspect header in simulation'}).click();
  await expect(page.locator('.embedded-twin')).toBeVisible({timeout:30000});
  expect(seen.filter(s => s.method === 'POST')).toEqual([]);
});

test('duty supervisor: declare, forecast, solver-evaluated interventions, end without closing incidents', async ({page}) => {
  const seen = backend(page);
  await login(page, 'demo-duty');
  await page.getByRole('button', {name:'Declare extreme weather'}).click();
  await expect(page.locator('.summary')).toContainText('Extreme weather declared');
  const declare = seen.find(s => s.url === '/api/v1/weather')!;
  expect(Object.keys(declare.body as object).sort()).toEqual(['action', 'at', 'event_id']);
  await page.getByText('Header pressure change').first().click();
  // header has no LAB parameter set: say so, offer the supported asset explicitly as a different one.
  await expect(page.locator('.forecast')).toContainText('No LAB parameter set for Gas header');
  await page.getByRole('button', {name:/Run for branch-a instead/}).click();
  await expect(page.locator('.forecast-table')).toContainText('-20.15 °C');
  await expect(page.locator('.forecast')).toContainText('MORE ICE');
  // Chart draws only the backend's own per-step series: 10 solver steps, no interpolation.
  await expect(page.locator('.forecast-chart')).toHaveAttribute('data-points', '10');
  await expect(page.locator('.forecast-chart figcaption')).toContainText('Backend solver steps 1–10');
  await expect(page.locator('.forecast-chart figcaption')).toContainText('latent plateau');
  await expect(page.locator('.forecast')).toContainText('approval NOT GRANTED');
  await expect(page.locator('.forecast')).toContainText('BOUNDS UNAVAILABLE');
  await expect(page.locator('.forecast .fc-head')).toContainText('SYNTHETIC LAB');
  await expect(page.locator('.forecast')).toContainText('not monitoring readings');
  // Long caveats are kept, folded under Details; heating without verified bounds is not in the main view.
  await expect(page.locator('.fc-details')).toContainText('component only');
  await expect(page.locator('.fc-details')).toContainText('max mass residual');
  await expect(page.locator('.forecast > p', {hasText: 'Heating'})).toHaveCount(0);
  await expect(page.locator('.fc-options tbody tr')).toHaveCount(3);
  await expect(page.locator('.forecast')).toContainText('not closure evidence');
  const created = seen.filter(s => s.url === LAB + 'runs').map(s => s.body as Record<string, unknown>);
  expect(created.map(b => [b.scenario, b.initial, b.target])).toEqual([['baseline', 'current', 'branch-a'], ['cold', 'snap1', 'branch-a']]);
  await page.getByRole('button', {name:'Overview'}).click();
  await page.getByRole('button', {name:'End declaration'}).click();
  await expect(page.locator('.weather')).toContainText('Incidents stay open');
  await expect(page.locator('.queue')).not.toContainText('CLOSED');
  expect(seen.some(s => /cases\/.*\/(confirm|propose)/.test(s.url))).toBe(false);
});

test('a refused backend run lists missing inputs and fills nothing', async ({page}) => {
  backend(page, {refuse: true});
  await login(page, 'demo-duty');
  await page.getByRole('button', {name:'Declare extreme weather'}).click();
  await page.getByText('Header pressure change').first().click();
  await page.getByRole('button', {name:/Run for branch-a instead/}).click();
  await expect(page.locator('.forecast')).toContainText('returned UNAVAILABLE for branch-a');
  await expect(page.locator('.forecast')).toContainText('wall, synchronized measurements. No values were filled in.');
  await expect(page.locator('.forecast-table')).toHaveCount(0);
});

test('no backend: declaration fails visibly and monitoring keeps working', async ({page}) => {
  await page.route('**/api/**', route => route.fulfill({status: 404, json: {}}));
  await login(page, 'demo-duty');
  await page.getByRole('button', {name:'Declare extreme weather'}).click();
  await expect(page.locator('.weather [role=alert]')).toContainText('backend proxy is not running');
  await expect(page.locator('.summary')).toContainText('Normal mode');
  await page.getByText('Header pressure change').first().click();
  await expect(page.locator('.record')).toContainText('case-1');
});

test('fresh LAB readings: early tick (NOT_DUE) is a quiet note, sensors show as status chips', async ({page}) => {
  backend(page);
  await login(page, 'demo-duty');
  await page.getByRole('button', {name:'Declare extreme weather'}).click();
  await page.getByText('Header pressure change').first().click();
  await page.getByRole('button', {name:'Collect fresh LAB readings'}).click();
  await expect(page.locator('.fc-sensors')).toContainText('Next sample not due yet');
  await expect(page.locator('.fc-chips li')).toHaveCount(4);
  await expect(page.locator('.fc-chips li.warn')).toContainText('SUSPECT');
  await expect(page.locator('.fc-sensors')).toContainText('SIMULATED');
  await expect(page.locator('.forecast [role=alert]')).toHaveCount(0);
  await expect(page.locator('.forecast')).not.toContainText('Changed by someone else');
});

test('LAB feed and last forecast survive leaving the incident; ending the declaration pauses the feed', async ({page}) => {
  test.setTimeout(120000);
  const seen = backend(page);
  await login(page, 'demo-duty');
  await page.getByRole('button', {name:'Declare extreme weather'}).click();
  await page.getByText('Header pressure change').first().click();
  await page.getByRole('button', {name:'Collect fresh LAB readings'}).click();
  await expect(page.locator('.fc-chips li')).toHaveCount(4);
  await page.getByRole('button', {name:/Run for branch-a instead/}).click();
  await expect(page.locator('.forecast-table')).toContainText('-20.15 °C');
  // Leave for the Overview and come back: no pause was sent, chips and results are still there.
  await page.getByRole('button', {name:'Overview'}).click();
  await page.getByRole('button', {name:'Active incidents'}).click();
  await page.getByText('Header pressure change').first().click();
  await expect(page.getByRole('button', {name:'Pause LAB sensor feed'})).toBeVisible();
  await expect(page.locator('.fc-chips li')).toHaveCount(4);
  await expect(page.locator('.forecast-table')).toContainText('-20.15 °C');
  expect(seen.some(s => s.url.endsWith('/pause'))).toBe(false);
  await page.getByRole('button', {name:'Overview'}).click();
  await page.getByRole('button', {name:'End declaration'}).click();
  await expect(page.locator('.weather')).toContainText('Incidents stay open');
  await expect.poll(() => seen.some(s => s.url.endsWith('/streams/s1/pause'))).toBe(true);
});
