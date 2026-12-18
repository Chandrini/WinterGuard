import { useEffect, useState } from "react";
import Scene from "./Scene.jsx";
import { tempColor, tempGradient, TEMP_STOPS } from "./colors.js";
import { runSimulation } from "./api.js";
import { heatingKw, scenario } from "./sim/engine.js";

const FEATURES = [
  { id: "adaptive", name: "Adaptive automation", ask: "What if the action fails?" },
  { id: "sensor", name: "Safe heating without a sensor", ask: "What if a sensor fails?" },
  { id: "cascade", name: "Freeze cascade prediction", ask: "What if one failure creates more?" },
  { id: "recovery", name: "False recovery detection", ask: "Has it really recovered?" },
];

export default function Simulation({ inputs, operator, onEdit, onLocation }) {
  const [feature, setFeature] = useState(null);
  const [step, setStep] = useState("problem");
  const [pumpOn, setPumpOn] = useState(false);
  const [result, setResult] = useState(() => scenario(inputs, null, "problem", false));
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    runSimulation(inputs, feature, step, pumpOn)
      .then((r) => { if (live) { setResult({ ...r, pumpOn }); setError(""); } })
      .catch(() => live && setError("The server didn't answer. Check the API address and try again."));
    return () => { live = false; };
  }, [inputs, feature, step, pumpOn]);

  const toggle = (id) => { setFeature(feature === id ? null : id); setStep("problem"); };

  return (
    <div className="sim">
      <header className="bar panel">
        <h1>Methane Frost</h1>
        <p><strong>{inputs.site}</strong>{inputs.place && <span>{inputs.place}</span>}<span>Air <b className="mono">{inputs.tAir} °C</b></span><span>Wind <b className="mono">{inputs.wind} m/s</b></span><span>Insulation <b className="mono">{inputs.insMm} mm</b></span><span className="tag">Synthetic demo data</span><span className="tag">Operator {operator || "demo"}</span></p>
        <button onClick={onLocation}>Change location</button>
        <button onClick={onEdit}>Edit pipes</button>
      </header>

      <section className="stage panel">
        <Scene net={result.net} marks={result.marks} pumpOn={Boolean(result.pumpOn)} onPump={() => setPumpOn((v) => !v)} />
        <div className="pumpbox">
          <button className={pumpOn ? "" : "primary"} aria-pressed={pumpOn} onClick={() => setPumpOn((v) => !v)}>
            {pumpOn ? "Turn pump off" : "Turn pump on"}
          </button>
          <span>{pumpOn ? "Gas and leachate are flowing" : "Pipes are empty"}</span>
        </div>
        <ul className="legend">
          <li>
            Wall temperature
            <span className="ramp" style={{ background: `linear-gradient(90deg, ${TEMP_STOPS.map(([t]) => `${tempColor(t)} ${((t + 20) / 52) * 100}%`).join(", ")})` }} />
            <span className="ticks"><em style={{ left: "0%" }}>-20</em><em style={{ left: "38.5%" }}>0</em><em style={{ left: "67%" }}>15</em><em style={{ left: "100%" }}>32 °C</em></span>
          </li>
          <li>
            Condensate map
            <span className="ramp risk" />
            <span className="ticks ends"><em>water forming</em><em>likely to ice</em></span>
          </li>
          <li className="key"><i className="key-heat" />Heater on</li>
          <li className="key"><i className="key-leach" />Leachate</li>
        </ul>
      </section>

      <aside className="panel">
        <h2>Features</h2>
        {FEATURES.map((f) => (
          <div key={f.id} className={`feature ${feature === f.id ? "on" : ""}`}>
            <button role="switch" aria-checked={feature === f.id} onClick={() => toggle(f.id)}>
              <span><b>{f.name}</b><small>{f.ask}</small></span>
              <span className="switch" aria-hidden="true" />
            </button>
            {feature === f.id && (
              <div className="detail">
                <div className="steps">
                  <button aria-pressed={step === "problem"} onClick={() => setStep("problem")}>The problem</button>
                  <button aria-pressed={step === "response"} onClick={() => setStep("response")}>What the system does</button>
                </div>
                <p aria-live="polite">{result.text}</p>
                {result.signals && (
                  <ul className="signals">
                    {result.signals.map(([name, ok, value]) => (
                      <li key={name} className={ok ? "ok" : "bad"}><b>{ok ? "✓" : "✕"}</b>{name}<span>{value}</span></li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        ))}
        {!feature && <p>{result.text}</p>}
        {result.warning && <p className="warn">{result.warning}</p>}
        {error && <p className="warn">{error}</p>}
        <p className="power">Heating power in use <strong>{heatingKw(result.net).toFixed(1)} kW</strong></p>
        <p className="fine">Simulated screening model. Not validated on a real landfill.</p>
      </aside>

      <ul className="readings">
        {Object.values(result.net).map((s) => (
          <li key={s.id} className="panel">
            <i className="strip" style={{ background: result.pumpOn ? tempGradient(s.temps) : "#5b6f85" }} />
            <span>{s.id[0] === "H" ? `Header ${s.id[1]}` : `Branch ${s.id}`}</span>
            <strong>{result.marks[s.id]?.sensorDead ? "No sensor" : `${s.wall.toFixed(1)} °C`}</strong>
            <small>{s.flow > 0 ? `${s.flow.toFixed(0)} scfm` : result.pumpOn ? "No flow" : "Pump off"}</small>
            <small>{s.heat > 0 ? `${s.heat} W/m` : result.marks[s.id]?.heaterBroken ? "Heater failed" : "Heater off"}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}
