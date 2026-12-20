import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { ApiError, createClient, explain, type Fetch } from '../src/api/client';
import { ARCHIVE_FACILITY, LAB_FACILITY, assetLinks, backendAsset, backendFacility, twinAsset } from '../src/api/assets';

const fixture = (name: string) => JSON.parse(readFileSync(new URL(`./fixtures/backend-lab/${name}`, import.meta.url), 'utf8'));
const routes: Record<string, string> = {
  '/api/v2/synthetic-regression-v1/registry': '01-registry.json',
  '/api/v2/synthetic-regression-v1/assessment/branch-a': '03-assessment-branch-a.json',
  '/api/v2/synthetic-regression-v1/twin/branch-a': '05-twin-branch-a.json',
  '/api/v2/synthetic-regression-v1/cases/0/20': '11-cases.json',
  '/api/v2/synthetic-regression-v1/cases/case-0f46a7bb40708076bc02c2fc': '12-case-branch-a.json',
  '/api/v2/synthetic-regression-v1/runs/3d6317ea1544419798952e7573f97a00/interventions': '10-interventions-S3.json',
  '/api/v2/synthetic-regression-v1/runs/f26f29aab85d467da2c780478d19f2bf/compare/3d6317ea1544419798952e7573f97a00': '09-comparison-S0-S3.json',
};
function fake(seen: {url: string; init?: RequestInit}[]): Fetch {
  return async (url, init) => {
    seen.push({url, init});
    const file = routes[url];
    return file ? new Response(JSON.stringify(fixture(file)), {status:200}) : new Response('{}', {status:401});
  };
}

test('client reads LAB fixtures same-origin, labelled, without credentials of its own', async () => {
  const seen: {url: string; init?: RequestInit}[] = [];
  const api = createClient(LAB_FACILITY, fake(seen));
  const cases = await api.cases();
  expect(cases.label).toBe('SYNTHETIC LAB');
  expect(cases.data.items[0]).toMatchObject({incident_id:'case-0f46a7bb40708076bc02c2fc', asset_id:'branch-a', state:'OPEN'});
  const detail = await api.caseById(cases.data.items[0].incident_id);
  expect(detail.data.incident.version).toBe(1);
  const plan = await api.interventions('3d6317ea1544419798952e7573f97a00');
  expect(plan.data).toMatchObject({advisory_status:'REVIEW_ONLY', human_approval_required:true, approval:'NOT_GRANTED'});
  expect(plan.data.heating).toMatchObject({status:'HEATING_WITHHELD', required_checks:['temperature','power','energy','safety']});
  const delta = await api.compare('f26f29aab85d467da2c780478d19f2bf', '3d6317ea1544419798952e7573f97a00');
  expect(delta.data.delta_ice_kg).toBeCloseTo(0.24684335672248814, 15);
  expect(delta.data.effect).toBe('MORE_ICE');
  await api.registry(); await api.assessment('branch-a'); await api.twin('branch-a');
  for (const {url, init} of seen) {
    expect(url.startsWith('/api/v2/synthetic-regression-v1/')).toBe(true);
    expect(init?.credentials).toBe('same-origin');
    expect(JSON.stringify(init?.headers ?? {})).not.toMatch(/authorization|bearer/i);
    expect(init?.method).toBe('GET');
  }
});

test('client errors explain without suggesting a bypass, and reject odd IDs before fetching', async () => {
  const seen: {url: string}[] = [];
  const api = createClient(LAB_FACILITY, fake(seen));
  await expect(api.sector('A')).rejects.toMatchObject({status:401});
  expect(explain(401)).toContain('Sign in again');
  await expect(api.caseById('../../v1/sessions/revoke')).rejects.toBeInstanceOf(ApiError);
  await expect(api.twin('a/b')).rejects.toBeInstanceOf(ApiError);
  expect(seen.map(s => s.url)).toEqual(['/api/v2/synthetic-regression-v1/sector/A']);
  expect(createClient(ARCHIVE_FACILITY, fake([])).label).toBe('ARCHIVE');
});

test('asset and facility mapping equals the backend handover and never guesses', () => {
  expect(assetLinks).toEqual(fixture('asset-mapping.json').mappings.map((m: Record<string, unknown>) => ({
    backendId:m.backendId, frontendId:m.frontendId, kind:m.kind, sector:m.sector, status:m.status})));
  expect(backendFacility('demo-landfill')).toBe('synthetic-regression-v1');
  expect(backendFacility('hansville-landfill')).toBeUndefined();
  expect(backendFacility('toString')).toBeUndefined();
  expect(twinAsset('branch-a')).toBe('branch-a');
  expect(twinAsset('collection')).toBeUndefined();
  expect(twinAsset('unknown')).toBeUndefined();
  for (const teaching of ['lt-01', 'ls-01', 'lp-01', 'ld-01', 'ls-02', 'lr-01']) expect(backendAsset(teaching)).toBeUndefined();
});

test('case actions send exactly the backend body, one operation id per intent, and surface the server code', async () => {
  const seen: {url: string; init?: RequestInit}[] = [];
  const fakeWrite: Fetch = async (url, init) => {
    seen.push({url, init});
    const body = JSON.parse(String(init?.body ?? '{}'));
    if (body.expected_version !== 1) return new Response(JSON.stringify({error:'request not accepted', code:'STALE_VERSION'}), {status:409});
    return new Response(JSON.stringify({incident:{incident_id:'case-1', state:'ACKNOWLEDGED', version:2}}), {status:201});
  };
  const api = createClient(LAB_FACILITY, fakeWrite);
  const ack = await api.act('case-1', 'ack', {expected_version:1, operation_id:'op-fixed'});
  expect(ack.data.incident.state).toBe('ACKNOWLEDGED');
  expect(seen[0].url).toBe('/api/v2/synthetic-regression-v1/cases/case-1/ack');
  expect(seen[0].init?.method).toBe('POST');
  expect(JSON.parse(String(seen[0].init?.body))).toEqual({expected_version:1, operation_id:'op-fixed'});
  await api.act('case-1', 'confirm', {expected_version:1, decision:'HUMAN_CONFIRM_CLOSURE', safe:true});
  expect(Object.keys(JSON.parse(String(seen[1].init?.body))).sort()).toEqual(['decision','expected_version','operation_id','safe']);
  expect(JSON.parse(String(seen[1].init?.body)).operation_id).toMatch(/^op-[0-9a-f]{32}$/);
  await expect(api.act('case-1', 'ack', {expected_version:7})).rejects.toMatchObject({status:409, code:'STALE_VERSION'});
  for (const s of seen) expect(JSON.stringify(s.init?.headers)).not.toMatch(/authorization/i);
});
