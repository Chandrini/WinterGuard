import React, { useEffect, useRef, useState } from "react";
import Globe from "globe.gl";
import { feature } from "topojson-client";
import { geoContains } from "d3-geo";
import borders from "world-atlas/countries-50m.json";
import earth from "./earth-blue-marble.jpg";
import relief from "./earth-topology.png";

const COUNTRIES = feature(borders, borders.objects.countries).features;
const COLD_SPOTS = [
  { name: "Leh", lat: 34.15, lon: 77.58 },
  { name: "Ulaanbaatar", lat: 47.89, lon: 106.91 },
  { name: "Harbin", lat: 45.8, lon: 126.53 },
  { name: "Winnipeg", lat: 49.9, lon: -97.14 },
  { name: "Anchorage", lat: 61.22, lon: -149.9 },
];
const coords = (lat, lon) => `${Math.abs(lat).toFixed(2)}° ${lat >= 0 ? "N" : "S"}, ${Math.abs(lon).toFixed(2)}° ${lon >= 0 ? "E" : "W"}`;

export default function Locate({ inputs, update, onBack, onNext }) {
  const holder = useRef(null), globe = useRef(null), picker = useRef(null), request = useRef(0);
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");
  const [noGlobe, setNoGlobe] = useState(false);
  // Bumped on every pick so choosing the same place again still turns the globe back to it.
  const [focus, setFocus] = useState(0);

  async function pick(lat, lon, name) {
    const id = ++request.current;
    const country = COUNTRIES.find((c) => geoContains(c, [lon, lat]))?.properties.name;
    const place = [name, country].filter(Boolean).join(", ") || "Open ocean";
    update({ lat, lon, place, tAir: "", wind: "" });
    setFocus((n) => n + 1);
    setNote("Getting this week's weather…");
    try {
      const res = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(3)}&longitude=${lon.toFixed(3)}&daily=temperature_2m_min,wind_speed_10m_max&wind_speed_unit=ms&forecast_days=7&timezone=auto`);
      const w = await res.json();
      if (id !== request.current) return;
      const tAir = Math.round(Math.min(...w.daily.temperature_2m_min));
      update({ tAir, wind: Math.round(Math.max(...w.daily.wind_speed_10m_max)) });
      setNote(tAir > 0 ? "No freezing forecast here this week. Lower the temperature to test a winter night." : "Weather filled in from the 7-day forecast.");
    } catch {
      if (id === request.current) setNote("Couldn't reach the weather service. Set the temperature and wind yourself.");
    }
  }
  useEffect(() => () => { request.current++; }, []);
  picker.current = pick;

  useEffect(() => {
    const el = holder.current;
    let g;
    try {
      g = new Globe(el)
        .backgroundColor("rgba(0,0,0,0)")
        .globeImageUrl(earth)
        .bumpImageUrl(relief)
        .atmosphereColor("#4f80d8")
        .atmosphereAltitude(0.14)
        .polygonsData(COUNTRIES)
        .polygonCapColor(() => "rgba(0,0,0,0)")
        .polygonSideColor(() => "rgba(0,0,0,0)")
        .polygonStrokeColor(() => "rgba(190,205,235,.4)")
        .polygonAltitude(0.004)
        .polygonsTransitionDuration(0)
        .polygonLabel((p) => `<div class="tip">${p.properties.name}</div>`)
        .labelsData(COLD_SPOTS)
        .labelLat("lat").labelLng("lon").labelText("name")
        .labelSize(1.1).labelDotRadius(0.45).labelAltitude(0.012)
        .labelColor(() => "#ffffff")
        .onLabelClick((d) => picker.current(d.lat, d.lon, d.name))
        .onGlobeClick(({ lat, lng }) => picker.current(lat, lng))
        .onPolygonClick((_, __, { lat, lng }) => picker.current(lat, lng))
        // Expose where the camera points so the turn-to-location behaviour can be checked.
        .onZoom(({ lat, lng }) => { el.dataset.view = `${lat.toFixed(1)},${lng.toFixed(1)}`; });
    } catch {
      setNoGlobe(true);
      return;
    }
    globe.current = g;
    const size = () => g.width(el.clientWidth).height(el.clientHeight);
    size();
    g.pointOfView({ lat: inputs.lat ?? 35, lng: inputs.lon ?? 75, altitude: 2 });
    g.controls().minDistance = 150;
    window.addEventListener("resize", size);
    return () => { window.removeEventListener("resize", size); g._destructor(); el.innerHTML = ""; globe.current = null; };
  }, []);

  useEffect(() => {
    const g = globe.current;
    if (!g || inputs.lat == null) return;
    const spot = [{ lat: inputs.lat, lng: inputs.lon }];
    g.ringsData(spot).ringColor(() => "#e3a83b").ringMaxRadius(4).ringPropagationSpeed(2).ringRepeatPeriod(700);
    g.pointsData(spot).pointColor(() => "#e3a83b").pointAltitude(0.09).pointRadius(0.35);
    // Drop any leftover drag momentum first; otherwise the globe drifts off the chosen place after turning.
    const controls = g.controls();
    if (controls.enableDamping) {
      controls.enableDamping = false;
      controls.update();
      controls.enableDamping = true;
    }
    g.pointOfView({ lat: inputs.lat, lng: inputs.lon, altitude: 1.1 }, 1200);
  }, [inputs.lat, inputs.lon, focus]);

  async function search(e) {
    e.preventDefault();
    if (!query.trim()) return;
    try {
      const geo = await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?count=1&name=${encodeURIComponent(query)}`)).json();
      const hit = geo.results?.[0];
      if (!hit) return setNote("Place not found. Try a nearby city.");
      pick(hit.latitude, hit.longitude, hit.name);
    } catch {
      setNote("Search needs an internet connection. Click the globe instead.");
    }
  }

  const number = (key, label, unit, min, max) => (
    <label>{label}
      <span className="unit">
        <input type="number" min={min} max={max} step="any" value={inputs[key]} onChange={(e) => {
          request.current++;
          setNote("Scenario inputs edited locally. Not a weather declaration.");
          update({ [key]: e.target.value === "" ? "" : Number(e.target.value) });
        }} />
        <b>{unit}</b>
      </span>
    </label>
  );

  return (
    <main className="locate">
      <div ref={holder} className="globe" aria-label="Spinning globe. Click to choose your landfill's location." />
      <section className="panel side">
        <button className="link" onClick={onBack}>Back</button>
        <h2>Where is your landfill?</h2>
        <form onSubmit={search} className="search">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search a town or city" aria-label="Search a town or city" />
          <button type="submit">Find</button>
        </form>
        <div className="chips">
          {COLD_SPOTS.map((s) => <button key={s.name} onClick={() => pick(s.lat, s.lon, s.name)}>{s.name}</button>)}
        </div>
        <div className="chosen" aria-live="polite">
          {inputs.lat == null ? <p>No location yet. Click anywhere on the globe.</p> : <><strong>{inputs.place}</strong><span>{coords(inputs.lat, inputs.lon)}</span></>}
        </div>
        <div className="pair">
          {number("tAir", "Coldest air", "°C", -50, 30)}
          {number("wind", "Wind", "m/s", 0, 30)}
        </div>
        <p className="note">{note}</p>
        {noGlobe && <p className="note">The 3D globe can't run in this browser. Search or pick a city above.</p>}
        <button className="primary wide" onClick={onNext} disabled={inputs.lat == null || inputs.tAir === "" || inputs.wind === ""}>Next: your pipes</button>
        <p className="fine">Drag to spin, scroll to zoom. Imagery: NASA Blue Marble. Weather: Open-Meteo.com.</p>
      </section>
    </main>
  );
}
