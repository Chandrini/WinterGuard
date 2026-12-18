// One place to swap the in-browser model for your AWS backend.
// Set VITE_API_URL in Amplify to call API Gateway instead. The Lambda must return
// the same shape that scenario() returns: { net, marks, text, warning, signals? }.
import { scenario } from "./sim/engine.js";

const API_URL = import.meta.env.VITE_API_URL;

export async function runSimulation(inputs, feature, step, pumpOn) {
  if (!API_URL) return scenario(inputs, feature, step, pumpOn);
  const res = await fetch(`${API_URL}/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ inputs, feature, step, pumpOn }),
  });
  if (!res.ok) throw new Error(`API ${res.status}`);
  return res.json();
}
