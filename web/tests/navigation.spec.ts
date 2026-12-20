import { expect, test } from '@playwright/test';
import { twinPropsFromUrl } from '../src/landfill/urlContext';
import { contextFor, labLink } from '../src/operator/twinContext';

test('twin URL context accepts only the demo facility and exact names', () => {
  const ctx = contextFor('demo-landfill', 'header', {id:'case-1', asset:'header', scenarioId:'Cold snap', simulationTimestampS:0});
  const link = labLink(ctx);
  expect(link.startsWith('/simulation-lab/landfill?')).toBe(true);
  expect(twinPropsFromUrl(link.slice(link.indexOf('?')))).toEqual({
    selectedAssetId:'header', selectedIncidentId:'case-1', scenario:'Cold snap',
    playback:{timestampS:0, playing:false, speed:240}
  });
  expect(twinPropsFromUrl('?facility=hansville-landfill&asset=header')).toEqual({});
  expect(twinPropsFromUrl('?asset=header&scenario=S3&timestampS=60')).toEqual({selectedAssetId:'header'});
  expect(twinPropsFromUrl('?incident=case-1')).toEqual({});
  expect(twinPropsFromUrl('?asset=<b>&timestampS=-1')).toEqual({});
  expect(twinPropsFromUrl('')).toEqual({});
});

test('dashboard link opens the standalone twin on the same asset', async ({page}) => {
  await page.goto('/simulation-lab/landfill?facility=demo-landfill&asset=branch-b&incident=case-1&scenario=Cold+snap&timestampS=0');
  await expect(page.locator('.net-title b')).toHaveText('Branch B', {timeout:30000});
  await expect(page.locator('.net-title span')).toContainText('· 0 min');
  await page.goto('/simulation-lab/landfill?facility=demo-landfill&asset=not-an-asset');
  await expect(page.getByRole('alert')).toContainText('Asset mapping unavailable', {timeout:30000});
});
