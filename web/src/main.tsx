import { createRoot } from 'react-dom/client';
import { PipeInspector, branchA, mockScenarioProvider } from './digital-twin';
import './shared/tokens.css';
import './host.css';

const benchmark = new URLSearchParams(window.location.search).has('benchmark');
const markRender = benchmark ? () => { performance.mark('winterguard:render-frame'); } : undefined;

createRoot(document.getElementById('root')!).render(
  <>
    <header className="host-bar">
      <a className="host-brand" href="/simulation-lab">
        <span aria-hidden="true" className="brand-mark">W</span> WinterGuard
      </a>
      <nav aria-label="Workspace">
        <a aria-current="page" href="/simulation-lab">Simulation Lab</a>
      </nav>
      <span className="host-status"><i /> Synthetic workspace</span>
    </header>
    <main>
      <PipeInspector asset={branchA} provider={mockScenarioProvider} onRenderFrame={markRender} />
    </main>
  </>,
);
