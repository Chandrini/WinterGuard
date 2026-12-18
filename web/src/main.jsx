import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./styles.css";
import Landing from "./Landing.jsx";
import Locate from "./Locate.jsx";
import Login from "./Login.jsx";
import Site from "./Site.jsx";
import Simulation from "./Simulation.jsx";
import { DEFAULTS } from "./sim/engine.js";

function App() {
  const [inputs, setInputs] = useState({ ...DEFAULTS, lat: null, lon: null });
  const [page, setPage] = useState("home");
  const [operator, setOperator] = useState("");
  const update = (v) => setInputs((s) => ({ ...s, ...v }));
  return (
    <>
      {page === "home" && <Landing onStart={() => setPage("globe")} />}
      {page === "globe" && <Locate inputs={inputs} update={update} onBack={() => setPage("home")} onNext={() => setPage("login")} />}
      {page === "login" && <Login site={inputs.site} onBack={() => setPage("globe")} onLogin={(id) => { setOperator(id); setPage("sim"); }} />}
      {page === "site" && <Site inputs={inputs} update={update} onBack={() => setPage("sim")} onNext={() => setPage("sim")} />}
      {page === "sim" && <Simulation inputs={inputs} operator={operator} onEdit={() => setPage("site")} onLocation={() => setPage("globe")} />}
    </>
  );
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
