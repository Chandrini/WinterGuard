import { useEffect, useRef, useState } from "react";
import { createWorld } from "./world3d.js";

export default function Scene({ net, marks, pumpOn, onPump }) {
  const holder = useRef(null), world = useRef(null), pump = useRef(onPump);
  const [failed, setFailed] = useState(false);
  pump.current = onPump;

  useEffect(() => {
    try {
      world.current = createWorld(holder.current, () => pump.current());
    } catch (err) {
      console.error(err);
      setFailed(true);
    }
    return () => { world.current?.dispose(); world.current = null; };
  }, []);

  useEffect(() => { world.current?.update({ net, marks, pumpOn }); }, [net, marks, pumpOn]);

  const summary = Object.values(net).map((s) => `${s.id} ${s.wall.toFixed(0)} degrees`).join(", ");
  return (
    <div ref={holder} className="scene" role="img" aria-label={`Simulated 3D landfill, pump ${pumpOn ? "on" : "off"}. Pipe temperatures: ${summary}`}>
      {failed && <p style={{ padding: 80 }}>The 3D view needs WebGL. Turn on hardware acceleration in your browser and reload.</p>}
    </div>
  );
}
