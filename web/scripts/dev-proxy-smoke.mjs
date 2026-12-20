// Live check of the development proxy. Run while backend.dev_server and `npm run dev`
// (with WG_DEV_TARGET=lab and WG_DEV_TOKEN set) are running:   node scripts/dev-proxy-smoke.mjs
// Prints PASS/FAIL per check. It never reads or prints the session token.
const app = 'http://127.0.0.1:5173';
const same = {'sec-fetch-site':'same-origin', origin:app};
const checks = [
  ['same-origin registry is 200 and LAB', '/api/v2/synthetic-regression-v1/registry', {headers:same}, async r => r.status === 200 && (await r.json()).facility === 'synthetic-regression-v1'],
  ['same-origin cases list is 200', '/api/v2/synthetic-regression-v1/cases/0/20', {headers:same}, async r => r.status === 200 && Array.isArray((await r.json()).items)],
  ['cross-site request is refused', '/api/v2/synthetic-regression-v1/registry', {headers:{'sec-fetch-site':'cross-site', origin:'http://evil.example'}}, async r => r.status !== 200],
  ['request without sec-fetch-site is refused', '/api/v2/synthetic-regression-v1/registry', {}, async r => r.status !== 200],
  ['browser-supplied Authorization is refused', '/api/v2/synthetic-regression-v1/registry', {headers:{...same, authorization:'Bearer x'}}, async r => r.status !== 200],
  ['control port path is not proxied', '/api/v2/../control', {headers:same}, async r => r.status !== 200 || !(await r.text()).includes('capability')],
  ['app page still served', '/simulation-lab/landfill', {}, async r => r.status === 200],
];
let failed = 0;
for (const [name, path, init, ok] of checks) {
  let pass = false;
  try { pass = await ok(await fetch(app + path, {...init, redirect:'manual'})); } catch (e) { pass = false; }
  console.log(`${pass ? 'PASS' : 'FAIL'}  ${name}`);
  if (!pass) failed++;
}
process.exit(failed ? 1 : 0);
