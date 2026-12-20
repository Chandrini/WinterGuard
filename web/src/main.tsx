import {lazy,Suspense} from 'react';
const Landfill=lazy(()=>import('./landfill/Landfill'));
const site=location.pathname.endsWith('/landfill');
import { SpatialLab } from './digital-twin/spatial/Lab';
import { createRoot } from 'react-dom/client';
import {branchA,mockScenarioProvider} from './digital-twin/scenario'
import { PipeInspector } from './digital-twin/PipeInspector';
import { twinPropsFromUrl } from './landfill/urlContext';
import './shared/tokens.css';
import './host.css';

const spatial = location.pathname.endsWith('/spatial');
const benchmark = new URLSearchParams(window.location.search).has('benchmark');
const markRender = benchmark ? () => { performance.mark('winterguard:render-frame'); } : undefined;

createRoot(document.getElementById('root')!).render(
  <>
    <header className="host-bar">
      <a className="host-brand" href="/simulation-lab">
        <span aria-hidden="true" className="brand-mark">W</span> WinterGuard
      </a>
      <nav aria-label="Workspace">
        <a aria-current={site?"page":undefined} href="/simulation-lab/landfill">Landfill</a>
        <a aria-current={spatial?'page':undefined} href="/simulation-lab/spatial">Spatial lab</a>
        <a aria-current={!site&&!spatial?'page':undefined} href="/simulation-lab">Replay</a>
      </nav>
      <span className="host-status"><i /> Synthetic workspace</span>
    </header>
    <main>
      {site ? <Suspense fallback="Loading site…"><Landfill {...twinPropsFromUrl(location.search)}/></Suspense> : spatial ? <SpatialLab onRenderFrame={markRender}/> : <PipeInspector asset={branchA} provider={mockScenarioProvider} onRenderFrame={markRender} />}
    </main>
  </>,
);
