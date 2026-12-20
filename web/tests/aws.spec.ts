import { expect, test } from '@playwright/test';
import { createClient } from '../src/api/client';
import { currentToken, resetAuth, signIn } from '../src/api/auth';

const header = (s: string) => btoa(s).replace(/=+$/, '');
const fakeToken = `${header('{"alg":"RS256"}')}.${header('{"username":"demo-gas-A"}')}.sig`;

test('Cognito sign-in keeps the token in memory and the client sends it only as X-WG-Auth', async () => {
  resetAuth();
  const calls: {url: string; init?: RequestInit}[] = [];
  const fake = (async (url: string, init?: RequestInit) => {
    calls.push({url, init});
    if (url === '/wg-config.json') return new Response(JSON.stringify({region:'ap-south-1', userPoolClientId:'abc123def456ghi789'}));
    if (url.startsWith('https://cognito-idp.ap-south-1.amazonaws.com/')) {
      const body = JSON.parse(String(init?.body));
      if (body.AuthParameters.PASSWORD !== 'Correct-Horse-1') return new Response('{}', {status:400});
      return new Response(JSON.stringify({AuthenticationResult:{AccessToken:fakeToken}}));
    }
    return new Response('{"items":[],"next_offset":null}');
  }) as typeof fetch;
  await expect(signIn('demo-gas-A', 'wrong', fake)).rejects.toThrow('Sign-in failed');
  expect(currentToken()).toBeNull();
  await signIn('demo-gas-A', 'Correct-Horse-1', fake);
  expect(currentToken()).toBe(fakeToken);
  await createClient(undefined, fake).cases();
  const api = calls.at(-1)!;
  expect(api.url).toBe('/api/v2/synthetic-regression-v1/cases/0/20');
  expect((api.init?.headers as Record<string, string>)['X-WG-Auth']).toBe(fakeToken);
  expect(JSON.stringify(api.init?.headers)).not.toMatch(/authorization/i);
  resetAuth();
});

test('deployed onboarding uses Cognito sign-in and refuses accounts without a demo role', async ({page}) => {
  test.setTimeout(120_000);   // onboarding renders the WebGL globe; slow on CPU-only Windows Chromium
  await page.route('**/wg-config.json', r => r.fulfill({json:{region:'ap-south-1', userPoolClientId:'abc123def456ghi789'}}));
  await page.route('https://cognito-idp.ap-south-1.amazonaws.com/', async r => {
    const body = JSON.parse(r.request().postData() || '{}');
    return body.AuthParameters.PASSWORD === 'Correct-Horse-1'
      ? r.fulfill({json:{AuthenticationResult:{AccessToken:fakeToken}}}) : r.fulfill({status:400, json:{}});
  });
  await page.route('https://api.open-meteo.com/**', r => r.fulfill({json:{daily:{temperature_2m_min:[-15], wind_speed_10m_max:[3]}}}));
  const run = 'a'.repeat(24);
  await page.route('**/api/v1/header-replay', async r => {
    expect(r.request().headers()['x-wg-auth']).toBe(fakeToken);
    await r.fulfill({json:{event:{run, synthetic:true, facility:'demo-landfill', asset:'header',
      incident:'case-1', owner:'demo-gas-A', sectors:['A','B'], initialPa:-300, finalPa:-180,
      deltaPa:120, ratePaPerS:2, seconds:60, receivedAt:'2026-12-20T12:00:00Z'}}});
  });
  await page.goto('/');
  await page.getByText('Get Started').click();
  await page.getByRole('button', {name:'Winnipeg'}).click();
  await page.getByText('Next: your pipes').click();
  await page.getByText('Continue to login').click();
  await expect(page.getByRole('heading', {name:'Operator sign-in'})).toBeVisible();
  await page.getByLabel('User name').fill('demo-gas-A');
  await page.getByLabel('Password').fill('nope');
  await page.getByRole('button', {name:'Sign in'}).click();
  await expect(page.getByRole('alert')).toContainText('Sign-in failed');
  await page.getByLabel('User name').fill('stranger');
  await page.getByLabel('Password').fill('Correct-Horse-1');
  await page.getByRole('button', {name:'Sign in'}).click();
  await expect(page.getByRole('alert')).toContainText('no demo operator role');
  await page.getByLabel('User name').fill('demo-gas-A');
  await page.getByRole('button', {name:'Sign in'}).click();
  await expect(page.getByRole('heading', {name:'Facility overview'})).toBeVisible();
  const cloud = page.getByRole('region', {name:'AWS header replay'});
  await expect(cloud).toContainText(run);
  await cloud.getByRole('button', {name:'Inspect cloud event in twin'}).click();
  await expect(page.locator('.twin-context')).toContainText('case-1 · header');
  await expect(page.locator('.twin-context')).toContainText(run);
  await expect(page.locator('.twin-context')).toContainText('-180 Pa gauge');
  expect(await page.evaluate(() => JSON.stringify(localStorage) + JSON.stringify(sessionStorage))).not.toContain(fakeToken);
});
