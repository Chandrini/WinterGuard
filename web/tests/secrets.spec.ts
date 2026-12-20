import { expect, test } from '@playwright/test';
import { readFileSync, readdirSync } from 'node:fs';

// The dev session must never reach the browser bundle or browser code.
const files = (dir: URL): URL[] => readdirSync(dir, {withFileTypes:true}).flatMap(e =>
  e.isDirectory() ? files(new URL(`${e.name}/`, dir)) : [new URL(e.name, dir)]);

test('built bundle and browser source hold no dev token, proxy target or auth header', () => {
  const dist = files(new URL('../dist/', import.meta.url)).filter(f => /\.(js|html|css|json)$/.test(f.pathname));
  expect(dist.length).toBeGreaterThan(0);
  for (const f of dist) {
    const text = readFileSync(f, 'utf8');
    expect(text, f.pathname).not.toMatch(/WG_DEV_TOKEN|WG_DEV_TARGET|127\.0\.0\.1:876[5-7]|Bearer /);
  }
  for (const f of files(new URL('../src/', import.meta.url)).filter(f => /\.(t|j)sx?$/.test(f.pathname))) {
    const text = readFileSync(f, 'utf8');
    expect(text, f.pathname).not.toMatch(/WG_DEV_|VITE_|Authorization|localStorage\.setItem\([^)]*(token|session)/i);
  }
});
