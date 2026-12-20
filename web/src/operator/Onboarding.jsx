import React, { lazy, useEffect, useState, Suspense } from 'react';
import { loadAuthConfig, signIn } from '../api/auth';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/inter';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import '../shared/tokens.css';
import './operator.css';
import roles from './replay.json';

const Locate = lazy(() => import('./Locate'));
const Dashboard = lazy(() => import('./Dashboard'));

const POINTS = [
  ['Underground cutaway', 'Follow the wells and branches to the shared gas header.'],
  ['Sector alerts', 'Identify the lead operator and other affected sectors.'],
  ['Simulation Lab', 'Inspect hypothetical conditions without changing monitoring data.'],
  ['Recovery review', 'Compare observations before human verification.'],
];
const STEPS = ["Choose your landfill on the globe", "Enter your pipe details", "Sign in to the operator demo"];

function Landing({ onStart }) {
  return (
    <main className="landing">
      <header className="topbar">
        <span className="brand">WinterGuard</span>
        <span className="tag">Synthetic demo data</span>
      </header>
      <div className="hero">
        <div>
          <h1>Keep landfill gas flowing through winter.</h1>
          <p className="sub">Winter monitoring for landfill gas collection</p>
          <p className="lead">Landfills give off warm, wet gas. In winter that water freezes and blocks the pipes. Inspect a synthetic underground network, investigate alerts and review recovery evidence.</p>
          <button className="primary" onClick={onStart}>Get Started</button>
          <ol className="steps-list">
            {STEPS.map((t, k) => <li key={t}><b>{k + 1}</b><span>{t}</span></li>)}
          </ol>
        </div>
        <section className="panel" aria-label="Features">
          <div className="points-head">Inside the control centre</div>
          <ul className="points">
            {POINTS.map(([t, d]) => <li key={t}><b>{t}</b><span>{d}</span></li>)}
          </ul>
        </section>
      </div>
      <footer className="foot">Simulated screening model. Not validated on a real landfill.</footer>
    </main>
  );
}

function Site({ inputs, update, onBack, onNext }) {
  const num = (k, label, unit, min, max) => (
    <label>{label}
      <span className="unit">
        <input type="number" required min={min} max={max} step="any" value={inputs[k]} onChange={(e) => update({ [k]: e.target.value === "" ? "" : Number(e.target.value) })} />
        <b>{unit}</b>
      </span>
    </label>
  );
  const choose = (k, label, options, unit) => (
    <div className="choice" role="group" aria-label={label}>
      <span>{label}</span>
      <div>
        {options.map((o) => <button type="button" key={o} aria-pressed={inputs[k] === o} onClick={() => update({ [k]: o })}>{o} {unit}</button>)}
      </div>
    </div>
  );
  const bore = 22 + inputs.diameterIn * 6, ins = inputs.insMm * 0.55;

  return (
    <main className="sitepage">
      <form className="panel site" onSubmit={(e) => { e.preventDefault(); onNext(); }}>
        <div>
          <button type="button" className="link" onClick={onBack}>Back to the globe</button>
          <h2>Tell us about your pipes</h2>
          <label>Site name<input required value={inputs.site} onChange={(e) => update({ site: e.target.value })} /></label>
          {choose("diameterIn", "Branch pipe size", [4, 6, 8, 10, 12], "in")}
          {choose("insMm", "Insulation", [0, 25, 50, 100], "mm")}
          <div className="pair">
            {num("branchLen", "Each branch length", "m", 10, 500)}
            {num("headerLen", "Each header section", "m", 10, 500)}
            {num("flow", "Total gas flow", "scfm", 20, 3000)}
            {num("tGas", "Gas temperature at wells", "°C", 5, 60)}
          </div>
          <button className="primary wide" type="submit">Continue to login</button>
        </div>
        <figure>
          <svg viewBox="-160 -160 320 320" role="img" aria-label={`Pipe cross-section, ${inputs.diameterIn} inch with ${inputs.insMm} millimetres of insulation`}>
            {inputs.insMm > 0 && <circle r={bore + ins} fill="#3b4a66" stroke="#6c7fa3" strokeWidth="3" />}
            <circle r={bore} fill="#0f1726" stroke="#93a0b8" strokeWidth="3" />
            <circle r={bore - 9} fill="#f2a33a" opacity=".85" />
            <path d={`M${-bore + 14} ${bore * 0.45} Q0 ${bore * 0.75} ${bore - 14} ${bore * 0.45} Q0 ${bore * 1.05} ${-bore + 14} ${bore * 0.45}Z`} fill="#58a6e8" />
            <text y="-6" textAnchor="middle">warm gas</text>
          </svg>
          <figcaption>
            <strong>{inputs.diameterIn} in pipe, {inputs.insMm} mm insulation</strong>
            Blue indicates condensate. Scenario settings are local; the monitoring replay uses its own fixed geometry and volumes.
          </figcaption>
        </figure>
      </form>
    </main>
  );
}


function Login({ site, onBack, onLogin }) {
  // AWS deployment: real Amazon Cognito sign-in. Local/demo: the original synthetic role picker.
  const [cognito, setCognito] = useState(undefined);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { loadAuthConfig().then(cfg => setCognito(!!cfg)); }, []);
  if (cognito === undefined) return <main className="sitepage"><p role="status">Loading sign-in…</p></main>;
  if (cognito) return <main className="sitepage">
    <form className="panel login" onSubmit={async event => {
      event.preventDefault();
      const form = event.currentTarget;
      setBusy(true); setError('');
      try {
        const name = await signIn(form.username.value.trim(), form.password.value);
        // Cognito user names match the synthetic demo roles (demo-gas-A, demo-duty, ...).
        if (!roles.assignments.some(role => role.subject === name)) throw new Error('Signed in, but this account has no demo operator role.');
        onLogin(name);
      }
      catch (e) { setError(e.message || 'Sign-in failed.'); setBusy(false); }
    }}>
      <button type="button" className="link" onClick={onBack}>Back to pipe configuration</button>
      <div><h2>Operator sign-in</h2><p className="login-site">{site}</p></div>
      <label>User name<input name="username" autoComplete="username" required maxLength={128}/></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required maxLength={256}/></label>
      {error && <p role="alert">{error}</p>}
      <button className="primary wide" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      <p className="fine">Amazon Cognito sign-in. Synthetic LAB data only; no equipment access.</p>
    </form>
  </main>;
  return <main className="sitepage">
    <form className="panel login" onSubmit={event => {
      event.preventDefault();
      onLogin(event.currentTarget.operator.value);
    }}>
      <button type="button" className="link" onClick={onBack}>Back to pipe configuration</button>
      <div><h2>Operator login</h2><p className="login-site">{site}</p></div>
      <label>Demo operator
        <select name="operator">{roles.assignments.map(role =>
          <option key={role.subject} value={role.subject}>{role.subject} · {role.department}</option>
        )}</select>
      </label>
      <button className="primary wide" type="submit">Login</button>
      <p className="fine">Synthetic demo only. No authentication or equipment access. Changes last for this session.</p>
    </form>
  </main>
}


function OperatorApp() {
  const [inputs, setInputs] = useState({
    site: 'Demo landfill', place: '', lat: null, lon: null, tAir: '', wind: '',
    diameterIn: 8, insMm: 25, branchLen: 100, headerLen: 100, flow: 200, tGas: 30
  });
  const [page, setPage] = useState('home');
  const [operator, setOperator] = useState('');
  function go(name) {
    setPage(name);
    window.scrollTo(0, 0);
  }
  const update = patch => setInputs(current => ({ ...current, ...patch }));
  return <Suspense fallback={<p role="status">Loading WinterGuard…</p>}>
    {page === 'home' && <Landing onStart={() => go('globe')} />}
    {page === 'globe' && <Locate inputs={inputs} update={update} onBack={() => go('home')} onNext={() => go('pipes')} />}
    {page === 'pipes' && <Site inputs={inputs} update={update} onBack={() => go('globe')} onNext={() => go('login')} />}
    {page === 'login' && <Login site={inputs.site} onBack={() => go('pipes')} onLogin={id => { setOperator(id); go('dashboard'); }} />}
    {page === 'dashboard' && <Dashboard inputs={inputs} operator={operator} exit={() => go('login')} />}
  </Suspense>;
}
createRoot(document.getElementById('root')).render(<OperatorApp />);
