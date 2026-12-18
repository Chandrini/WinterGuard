const POINTS = [
  ["Adaptive automation", "If one fix fails, it picks another."],
  ["Safe heating without a sensor", "A dead sensor does not stop the heating."],
  ["Freeze cascade prediction", "Shows which pipe will freeze next."],
  ["False recovery detection", "Warm is not the same as recovered."],
];

const STEPS = ["Choose your landfill on the globe", "Enter your pipe details", "Run the simulation and try the features"];

export default function Landing({ onStart }) {
  return (
    <main className="landing">
      <header className="topbar">
        <span className="brand">Methane Frost</span>
        <span className="tag">Synthetic demo data</span>
      </header>
      <div className="hero">
        <div>
          <h1>Find where landfill gas pipes will freeze, and show how to keep them warm.</h1>
          <p className="sub">Winter freeze simulation for landfill gas collection</p>
          <p className="lead">Landfills give off warm, wet gas. In winter that water freezes and blocks the pipes. We simulate your site, find where it will freeze and show how to keep it warm.</p>
          <button className="primary" onClick={onStart}>Get Started</button>
          <ol className="steps-list">
            {STEPS.map((t, k) => <li key={t}><b>{k + 1}</b><span>{t}</span></li>)}
          </ol>
        </div>
        <section className="panel" aria-label="Features">
          <div className="points-head">Four features you can switch on in the simulation</div>
          <ul className="points">
            {POINTS.map(([t, d]) => <li key={t}><b>{t}</b><span>{d}</span></li>)}
          </ul>
        </section>
      </div>
      <footer className="foot">Simulated screening model. Not validated on a real landfill.</footer>
    </main>
  );
}
