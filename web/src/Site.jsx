export default function Site({ inputs, update, onBack, onNext }) {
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
          <button type="button" className="link" onClick={onBack}>Back to the simulation</button>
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
          <button className="primary wide" type="submit">Update simulation</button>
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
            The blue pool is condensed water. It is what freezes at {inputs.tAir} °C outside.
          </figcaption>
        </figure>
      </form>
    </main>
  );
}
