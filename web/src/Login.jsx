import { useState } from "react";

export default function Login({ site, onBack, onLogin }) {
  const [id, setId] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);

  return (
    <main className="sitepage">
      <form className="panel login" onSubmit={(e) => { e.preventDefault(); onLogin(id.trim()); }}>
        <button type="button" className="link" onClick={onBack}>Back to the globe</button>
        <div>
          <h2>Operator login</h2>
          <p className="login-site">{site || "Demo landfill"}</p>
        </div>
        <label>Operator ID
          <input value={id} onChange={(e) => setId(e.target.value)} placeholder="e.g. OP-1042" autoComplete="username" autoCapitalize="characters" spellCheck="false" />
        </label>
        <label>Password
          <span className="unit">
            <input type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
            <button type="button" className="show" aria-pressed={show} onClick={() => setShow((v) => !v)}>{show ? "Hide" : "Show"}</button>
          </span>
        </label>
        <button className="primary wide" type="submit">Login</button>
        <p className="fine">Demo login. No ID or password is checked or stored, and this is not real security.</p>
      </form>
    </main>
  );
}
