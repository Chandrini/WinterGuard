// The 3D landfill. React only calls update() with the latest model results; everything animated lives here.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { CSS2DRenderer, CSS2DObject } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { tempColor, tempRgb } from "./colors.js";
import { BINS, LOW_POINT, SAFE_C } from "./sim/engine.js";

const WELLS = { A: -8, B: -3.5, C: 1, D: 5.5 };
const JOINTS = [-6.2, -1.7, 2.8, 7.3, 10.2];
const FILL_SPEED = 7; // scene units per second the fluid front moves

const V = (x, y, z) => new THREE.Vector3(x, y, z);
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const lambert = (color, extra = {}) => new THREE.MeshLambertMaterial({ color, ...extra });

/** Straight runs joined by rounded elbows. */
function route(points, r = 0.45) {
  const path = new THREE.CurvePath();
  let from = points[0];
  for (let k = 1; k < points.length - 1; k++) {
    const p = points[k];
    const a = p.clone().add(points[k - 1].clone().sub(p).setLength(r));
    const b = p.clone().add(points[k + 1].clone().sub(p).setLength(r));
    path.add(new THREE.LineCurve3(from, a));
    path.add(new THREE.QuadraticBezierCurve3(a, p, b));
    from = b;
  }
  path.add(new THREE.LineCurve3(from, points.at(-1)));
  return path;
}

function canvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return [c, c.getContext("2d")];
}

function canvasTexture(c) {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

const seeded = (seed) => () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

function topTexture() {
  const [c, g] = canvas(1024, 512), r = seeded(5);
  g.fillStyle = "#34483f"; g.fillRect(0, 0, 1024, 512);
  for (let k = 0; k < 2600; k++) {
    g.fillStyle = ["#2b3d36", "#40564a", "#4d5b45", "#2f3f42"][k % 4];
    g.fillRect(r() * 1024, r() * 512, 3 + r() * 9, 2 + r() * 4);
  }
  for (let k = 0; k < 190; k++) {
    const x = r() * 1024, y = r() * 512, s = 8 + r() * 34, a = 0.14 + r() * 0.32;
    const grad = g.createRadialGradient(x, y, 0, x, y, s);
    grad.addColorStop(0, `rgba(224,242,255,${a})`); grad.addColorStop(1, "rgba(224,242,255,0)");
    g.fillStyle = grad; g.fillRect(x - s, y - s, s * 2, s * 2);
  }
  return canvasTexture(c);
}

/** The cut face of the landfill: snow, cover soil, waste, liner, leachate drain, clay. */
function sectionTexture() {
  const [c, g] = canvas(1536, 256), r = seeded(9);
  const layers = [[0, 8, "#eef8ff"], [8, 44, "#8a6e4e"], [44, 204, "#4d3d31"], [204, 212, "#101418"], [212, 238, "#8c8a78"], [238, 256, "#5d6b66"]];
  layers.forEach(([a, b, col]) => { g.fillStyle = col; g.fillRect(0, a, 1536, b - a); });
  for (let k = 0; k < 2200; k++) {
    g.fillStyle = ["#7d654e", "#2f251f", "#66705a", "#8f7f68", "#3b4652"][k % 5];
    g.save(); g.translate(r() * 1536, 50 + r() * 148); g.rotate(r() * 3); g.fillRect(-6, -2, 5 + r() * 11, 2 + r() * 4); g.restore();
  }
  for (let k = 0; k < 700; k++) {
    g.fillStyle = k % 2 ? "#b4b19b" : "#6e6c5e";
    g.beginPath(); g.arc(r() * 1536, 214 + r() * 22, 2 + r() * 3, 0, 7); g.fill();
  }
  return canvasTexture(c);
}

function quad(a, b, c, d, material, uvs) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute([a, b, c, a, c, d].flatMap((p) => p.toArray()), 3));
  const uv = uvs ?? [[0, 0], [1, 0], [1, 1], [0, 1]];
  geo.setAttribute("uv", new THREE.Float32BufferAttribute([0, 1, 2, 0, 2, 3].flatMap((k) => uv[k]), 2));
  geo.computeVertexNormals();
  return new THREE.Mesh(geo, material);
}

// Fluid: colour comes from a 1-pixel-high texture along the pipe, motion from "phase".
const fluidVertex = `
  varying vec2 vUv; varying vec3 vN; varying vec3 vView;
  void main() {
    vUv = uv; vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vN = normalize(normalMatrix * normal); vView = -mv.xyz;
    gl_Position = projectionMatrix * mv;
  }`;
const fluidFragment = `
  uniform sampler2D colors; uniform float fill, phase, len;
  varying vec2 vUv; varying vec3 vN; varying vec3 vView;
  void main() {
    if (vUv.x > fill) discard;
    vec3 base = texture2D(colors, vec2(vUv.x, 0.5)).rgb;
    float s = vUv.x * len - phase, a = vUv.y * 6.2831;
    float wave = sin(s * 5.2 + sin(a * 2.0 + s * 1.7) * 1.6) * 0.5 + 0.5;
    float ripple = sin(s * 11.0 - a * 3.0 + sin(s * 3.0)) * 0.5 + 0.5;
    float light = 0.62 + 0.38 * abs(dot(normalize(vN), normalize(vView)));
    vec3 col = base * light * (0.72 + 0.45 * wave) + vec3(0.55, 0.8, 1.0) * pow(ripple * wave, 4.0) * 0.7;
    float front = fill < 0.999 ? smoothstep(0.55 / len, 0.0, fill - vUv.x) : 0.0;
    gl_FragColor = vec4(mix(col, vec3(1.0), front * 0.85), 1.0);
    #include <colorspace_fragment>
  }`;
// Glass shell: bright at the rim, frosted where the wall is at or below 0 °C.
const shellFragment = `
  uniform sampler2D frost; uniform float len;
  varying vec2 vUv; varying vec3 vN; varying vec3 vView;
  float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
  void main() {
    float rim = pow(1.0 - abs(dot(normalize(vN), normalize(vView))), 1.8);
    float ice = texture2D(frost, vec2(vUv.x, 0.5)).r;
    float grain = step(0.55, hash(floor(vec2(vUv.x * len * 16.0, vUv.y * 14.0))));
    vec3 col = mix(vec3(0.62, 0.8, 0.95), vec3(1.0), ice);
    float alpha = 0.07 + rim * 0.62 + ice * (0.04 + grain * 0.26);
    gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.95));
    #include <colorspace_fragment>
  }`;

function rowTexture(n) {
  const t = new THREE.DataTexture(new Uint8Array(n * 4).fill(255), n, 1, THREE.RGBAFormat);
  t.magFilter = t.minFilter = THREE.LinearFilter;
  t.needsUpdate = true;
  return t;
}

function fluidPipe(curve, radius) {
  const len = curve.getLength(), segs = Math.ceil(len * 14);
  const colors = rowTexture(96), frost = rowTexture(96);
  colors.colorSpace = THREE.SRGBColorSpace;
  frost.image.data.fill(0);
  const fluid = new THREE.Mesh(new THREE.TubeGeometry(curve, segs, radius * 0.72, 12), new THREE.ShaderMaterial({
    uniforms: { colors: { value: colors }, fill: { value: 0 }, phase: { value: 0 }, len: { value: len } },
    vertexShader: fluidVertex, fragmentShader: fluidFragment,
  }));
  const shell = new THREE.Mesh(new THREE.TubeGeometry(curve, segs, radius, 16), new THREE.ShaderMaterial({
    uniforms: { frost: { value: frost }, len: { value: len } },
    vertexShader: fluidVertex, fragmentShader: shellFragment, transparent: true, depthWrite: false,
  }));
  shell.renderOrder = 3;

  // bright streaks carried along by the flow, so direction is obvious
  const n = Math.ceil(len * 2.4);
  const drops = new THREE.InstancedMesh(new THREE.SphereGeometry(radius * 0.2, 6, 5),
    new THREE.MeshBasicMaterial({ color: "#f4fcff", transparent: true, opacity: 0.9 }), n);
  drops.frustumCulled = false;
  drops.renderOrder = 2;

  const collars = new THREE.Group(); // joints along the pipe
  for (let s = 1.4; s < len - 0.6; s += 2.2) {
    const m = new THREE.Mesh(new THREE.TorusGeometry(radius * 1.04, radius * 0.17, 8, 18), lambert("#9fb4c9"));
    m.position.copy(curve.getPointAt(s / len));
    m.quaternion.setFromUnitVectors(V(0, 0, 1), curve.getTangentAt(s / len));
    collars.add(m);
  }
  const group = new THREE.Group();
  group.add(fluid, shell, drops, collars);
  return { curve, len, radius, group, fluid, shell, drops, colors, frost, fill: 0, phase: 0, speed: 0, start: 0 };
}

const dummy = new THREE.Object3D();
function moveDrops(p) {
  const n = p.drops.count;
  for (let k = 0; k < n; k++) {
    const u = (((k / n + p.phase / p.len) % 1) + 1) % 1;
    const at = p.curve.getPointAt(u), dir = p.curve.getTangentAt(u);
    const a = k * 2.4, side = V(-dir.z, 0, dir.x);
    if (side.lengthSq() < 0.01) side.set(1, 0, 0);
    side.normalize().applyAxisAngle(dir, a).multiplyScalar(p.radius * 0.5);
    dummy.position.copy(at).add(side);
    dummy.quaternion.setFromUnitVectors(V(0, 0, 1), dir);
    const s = u <= p.fill - 0.01 && p.speed > 0 ? 1 : 0;
    dummy.scale.set(s, s, s * 3.2);
    dummy.updateMatrix();
    p.drops.setMatrixAt(k, dummy.matrix);
  }
  p.drops.instanceMatrix.needsUpdate = true;
}

function tag(className, text = "") {
  const el = document.createElement("div");
  el.className = className;
  el.textContent = text;
  const o = new CSS2DObject(el);
  return o;
}

function box(w, h, d, color, x, y, z, extra) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), lambert(color, extra));
  m.position.set(x, y, z);
  return m;
}

function cylinder(r, h, color, x, y, z, extra) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 18), lambert(color, extra));
  m.position.set(x, y, z);
  return m;
}

/** A motor-driven pump with a spinning impeller and a status lamp. */
function pumpUnit(scale) {
  const g = new THREE.Group();
  g.add(box(1.9, 0.18, 1.3, "#51657d", 0, 0.09, 0));
  const casing = cylinder(0.55, 0.5, "#2f8fd0", -0.3, 0.75, 0);
  casing.rotation.x = Math.PI / 2;
  const motor = cylinder(0.32, 0.8, "#f2c14b", 0.45, 0.75, 0);
  motor.rotation.z = Math.PI / 2;
  const rotor = new THREE.Group();
  for (let k = 0; k < 4; k++) {
    const blade = box(0.09, 0.8, 0.04, "#f4fcff", 0, 0, 0);
    blade.rotation.z = (k * Math.PI) / 4;
    rotor.add(blade);
  }
  rotor.position.set(-0.3, 0.75, 0.29);
  const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 10), new THREE.MeshBasicMaterial({ color: "#ff5a4d" }));
  lamp.position.set(0.45, 1.25, 0);
  g.add(casing, motor, rotor, lamp, box(0.5, 0.4, 0.6, "#3d516a", -0.3, 0.35, 0), box(0.4, 0.4, 0.6, "#3d516a", 0.45, 0.35, 0));
  g.scale.setScalar(scale);
  g.traverse((o) => { o.userData.pump = true; });
  return { group: g, rotor, lamp };
}

function scenery(scene) {
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(220, 160), lambert("#1c2638"));
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -4.22;
  scene.add(ground);

  const road = box(44, 0.03, 1.6, "#0d141f", 1, -4.19, 8.7);
  scene.add(road);
  for (let x = -20; x < 23; x += 2) scene.add(box(0.8, 0.02, 0.09, "#f2c14b", x, -4.16, 8.7));

  const r = seeded(31), spots = [];
  while (spots.length < 150) {
    const x = -30 + r() * 62, z = -20 + r() * 27;
    if (x > -15.5 && x < 20.5 && z > -9) continue; // keep the landfill and tank clear
    spots.push([x, z, 0.7 + r() * 0.8]);
  }
  const trees = [[new THREE.ConeGeometry(0.75, 2.1, 7), "#173a3a", 1.05], [new THREE.ConeGeometry(0.34, 0.85, 7), "#e6f5ff", 1.75]];
  for (const [geo, color, lift] of trees) {
    const mesh = new THREE.InstancedMesh(geo, lambert(color), spots.length);
    spots.forEach(([x, z, s], k) => {
      dummy.position.set(x, -4.2 + lift * s, z);
      dummy.quaternion.identity();
      dummy.scale.set(s, s, s);
      dummy.updateMatrix();
      mesh.setMatrixAt(k, dummy.matrix);
    });
    scene.add(mesh);
  }


}

function landfill(scene) {
  const top = [V(-11, 0, 5.2), V(13.5, 0, 5.2), V(13.5, 0, -6.5), V(-11, 0, -6.5)];
  const base = [V(-13.6, -4.2, 5.2), V(16.1, -4.2, 5.2), V(16.1, -4.2, -9), V(-13.6, -4.2, -9)];
  scene.add(quad(top[0], top[1], top[2], top[3], lambert("#ffffff", { map: topTexture() })));
  const side = lambert("#2d3a4d", { side: THREE.DoubleSide });
  for (const [a, b] of [[1, 2], [2, 3], [3, 0]]) scene.add(quad(base[a], base[b], top[b], top[a], side));
  const u = (p) => [(p.x + 13.6) / 29.7, (p.y + 4.2) / 4.2];
  const face = [base[0], base[1], top[1], top[0]];
  scene.add(quad(...face, new THREE.MeshBasicMaterial({ map: sectionTexture(), color: "#c4ccd4" }), face.map(u)));
  const rim = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(top), new THREE.LineBasicMaterial({ color: "#dff4ff" }));
  scene.add(rim);
}

export function createWorld(holder, onPump) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
  holder.appendChild(renderer.domElement);
  const labels = new CSS2DRenderer();
  labels.domElement.className = "labels3d";
  holder.appendChild(labels.domElement);

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog("#101a2b", 42, 80);
  scene.add(new THREE.HemisphereLight("#c5d5ee", "#1a2433", 1.8));
  const moon = new THREE.DirectionalLight("#dceeff", 1.5);
  moon.position.set(-9, 16, 11);
  scene.add(moon);

  scenery(scene);
  landfill(scene);

  const camera = new THREE.PerspectiveCamera(33, 1, 0.5, 200);
  const target = V(1.6, -1.2, 0.4), view = V(-0.2, 0.62, 0.76).normalize();
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(target);
  controls.enablePan = false;
  controls.enableDamping = true;
  controls.minPolarAngle = 0.45;
  controls.maxPolarAngle = 1.3;
  controls.minAzimuthAngle = -0.85;
  controls.maxAzimuthAngle = 0.65;

  // ---- pipes ----
  const pipes = {};
  const lows = {};
  Object.entries(WELLS).forEach(([id, x], k) => {
    const end = x + 1.8;
    const curve = route([V(x, -2.9, 5.45), V(x, 0.6, 5.45), V(x, 0.6, 1.9), V(end, 0.6, -0.1), V(end, 0.6, -2.2), V(end, 1, -3)]);
    const p = fluidPipe(curve, 0.23);
    p.rise = 3.3 / p.len; // share of the pipe that is the well itself
    p.kind = "branch";
    pipes[id] = p;
    // well casing, slotted below ground, and a yellow wellhead
    const casing = cylinder(0.34, 3.3, "#cfe3f5", x, -1.55, 5.45, { transparent: true, opacity: 0.2, depthWrite: false });
    scene.add(casing);
    for (let j = 0; j < 7; j++) {
      const slot = new THREE.Mesh(new THREE.TorusGeometry(0.34, 0.025, 6, 20), lambert("#e9f6ff"));
      slot.rotation.x = Math.PI / 2;
      slot.position.set(x, -2.9 + j * 0.28, 5.45);
      scene.add(slot);
    }
    scene.add(cylinder(0.36, 0.22, "#f2c14b", x, 0.12, 5.45));
    const name = tag("name3d", `Well ${id}`);
    name.position.set(x + 0.95, -1.3, 5.55);
    scene.add(name);
    p.order = k;
  });
  ["H1", "H2", "H3", "H4"].forEach((id, k) => {
    const p = fluidPipe(route([V(JOINTS[k], 1, -3), V(JOINTS[k + 1], 1, -3)]), 0.33);
    p.rise = 0;
    p.kind = "header";
    pipes[id] = p;
    const hub = new THREE.Mesh(new THREE.SphereGeometry(0.43, 16, 12), lambert("#b8c9da"));
    hub.position.set(JOINTS[k], 1, -3);
    scene.add(hub);
  });
  const uOf = (p, along) => p.rise + (1 - p.rise) * along; // fraction of section length -> fraction of drawn pipe

  for (const [id, p] of Object.entries(pipes)) {
    scene.add(p.group);
    // supports
    for (let a = 0.18; a < 0.95; a += 0.27) {
      const at = p.curve.getPointAt(uOf(p, a));
      scene.add(box(0.12, at.y - p.radius, 0.12, "#8395aa", at.x, (at.y - p.radius) / 2, at.z));
    }
    // drip pot at the low point: water collects here
    const at = p.curve.getPointAt(uOf(p, LOW_POINT[p.kind]));
    const h = at.y - p.radius;
    const pot = cylinder(0.3, h, "#cfe9ff", at.x, h / 2, at.z, { transparent: true, opacity: 0.28, depthWrite: false });
    const water = cylinder(0.24, h, "#2fa8ff", at.x, 0, at.z, { emissive: "#0d4f8a" });
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.66, 0.07, 8, 32), new THREE.MeshBasicMaterial({ color: "#ff3d9a", transparent: true }));
    ring.rotation.x = Math.PI / 2;
    ring.position.set(at.x, 0.1, at.z);
    ring.visible = false;
    scene.add(pot, water, ring);
    lows[id] = { pot, water, ring, h, at };

    // heating coils
    const coils = new THREE.InstancedMesh(new THREE.TorusGeometry(p.radius * 1.25, 0.032, 6, 20), new THREE.MeshBasicMaterial({ color: "#ff7a2e" }), 8);
    for (let j = 0; j < 8; j++) {
      const u = uOf(p, 0.08 + j * 0.12);
      dummy.position.copy(p.curve.getPointAt(u));
      dummy.quaternion.setFromUnitVectors(V(0, 0, 1), p.curve.getTangentAt(u));
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      coils.setMatrixAt(j, dummy.matrix);
    }
    coils.visible = false;
    scene.add(coils);
    p.coils = coils;

    // icicles where the wall is at or below 0 °C
    const ice = new THREE.InstancedMesh(new THREE.ConeGeometry(0.07, 0.42, 6), lambert("#e4f7ff", { emissive: "#3a5a70" }), 20);
    ice.frustumCulled = false;
    scene.add(ice);
    p.ice = ice;

    // temperature sensor clamped to the pipe
    const su = uOf(p, p.kind === "branch" ? 0.86 : 0.45);
    const pos = p.curve.getPointAt(su);
    const sensor = new THREE.Group();
    const led = new THREE.Mesh(new THREE.SphereGeometry(0.11, 10, 8), new THREE.MeshBasicMaterial({ color: "#6dffb5" }));
    led.position.y = 0.55;
    sensor.add(box(0.34, 0.22, 0.34, "#1d2f45", 0, 0, 0), cylinder(0.025, 0.4, "#dfefff", 0, 0.3, 0), led);
    sensor.position.copy(pos).y += p.radius + 0.1;
    scene.add(sensor);
    const label = tag("tag3d");
    label.position.copy(sensor.position).y += p.kind === "branch" ? 0.95 : id === "H2" || id === "H4" ? 1.75 : 1.15;
    scene.add(label);
    p.sensor = { led, label: label.element };
  }

  // ---- blower (the gas pump), flare, leachate line ----
  const blower = pumpUnit(1.15);
  blower.group.position.set(11.1, 0, -3);
  scene.add(blower.group);
  scene.add(box(0.8, 0.4, 0.4, "#b8c9da", 10.45, 0.95, -3));
  scene.add(box(2.2, 1.3, 1.6, "#3b587e", 11.2, 0.65, -5.3), box(2.4, 0.16, 1.8, "#f4fbff", 11.2, 1.38, -5.3),
    box(0.4, 0.4, 0.05, "#ffd978", 10.7, 0.75, -4.47, { emissive: "#c99a2e" }), box(0.4, 0.4, 0.05, "#ffd978", 11.7, 0.75, -4.47, { emissive: "#c99a2e" }));
  scene.add(cylinder(0.27, 3.6, "#8fa2ba", 12.8, 1.8, -3.6), box(1.2, 0.2, 0.2, "#8fa2ba", 12.2, 0.8, -3.3));
  const flame = new THREE.Group();
  const outer = new THREE.Mesh(new THREE.ConeGeometry(0.34, 1.2, 10), new THREE.MeshBasicMaterial({ color: "#ff8a2a", transparent: true, opacity: 0.9 }));
  const inner = new THREE.Mesh(new THREE.ConeGeometry(0.17, 0.7, 10), new THREE.MeshBasicMaterial({ color: "#ffe58a" }));
  inner.position.set(0, -0.2, 0.16);
  flame.add(outer, inner);
  flame.position.set(12.8, 4.2, -3.6);
  flame.visible = false;
  const glow = new THREE.PointLight("#ff9a3a", 0, 12, 1.5);
  glow.position.copy(flame.position);
  scene.add(flame, glow);

  const leach = fluidPipe(route([V(-11.9, -3.6, 5.5), V(12.6, -3.85, 5.5), V(12.6, 0.8, 5.5), V(12.6, 0.8, 3.2), V(16.6, 0.8, 3.2), V(17.6, -2.1, 3.2)]), 0.2);
  scene.add(leach.group);
  for (let x = -11.2; x < 12; x += 0.55) scene.add(box(0.09, 0.07, 0.02, "#10161c", x, -3.6 - (x + 11.9) * 0.0102 + 0.19, 5.52));
  const leachPixels = leach.colors.image.data;
  for (let k = 0; k < 96; k++) leachPixels.set([150, 170, 62, 255], k * 4);
  leach.colors.needsUpdate = true;
  const sumpPump = pumpUnit(0.8);
  sumpPump.group.position.set(14.2, 0, 2.2);
  scene.add(sumpPump.group, cylinder(0.46, 3.7, "#cfe3f5", 12.6, -1.9, 5.5, { transparent: true, opacity: 0.18, depthWrite: false }));
  scene.add(cylinder(1.25, 2.1, "#8b9bb0", 17.8, -3.15, 3.2), cylinder(1.32, 0.14, "#f4fbff", 17.8, -2.05, 3.2));

  const names = [["Gas pump (blower)", 11.3, 0.1, -1.5], ["Flare", 12.8, 5.4, -3.6], ["Leachate pipe", -10.2, -2.95, 5.6],
    ["Leachate pump", 14.4, 1.75, 2.2], ["Leachate tank", 17.8, -1.2, 3.2]];
  for (const [text, x, y, z] of names) {
    const n = tag("name3d", text);
    n.position.set(x, y, z);
    scene.add(n);
  }

  // ---- condensate map painted on the landfill surface ----
  const [mapCanvas, mapCtx] = canvas(1024, 512);
  const mapTexture = canvasTexture(mapCanvas);
  const overlay = new THREE.Mesh(new THREE.PlaneGeometry(24.5, 11.7), new THREE.MeshBasicMaterial({ map: mapTexture, transparent: true, depthWrite: false }));
  overlay.rotation.x = -Math.PI / 2;
  overlay.position.set(1.25, 0.03, -0.65);
  scene.add(overlay);

  function blot(at, radius, freeze, alpha) {
    const x = ((at.x + 11) / 24.5) * 1024, y = ((at.z + 6.5) / 11.7) * 512, r = (radius / 24.5) * 1024;
    const col = [0, 1, 2].map((k) => Math.round([150, 104, 255][k] + ([255, 40, 140][k] - [150, 104, 255][k]) * freeze));
    const g = mapCtx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, `rgba(${col},${alpha})`);
    g.addColorStop(1, `rgba(${col},0)`);
    mapCtx.fillStyle = g;
    mapCtx.fillRect(x - r, y - r, r * 2, r * 2);
  }

  // ---- extra things some features show ----
  const extras = new THREE.Group();
  scene.add(extras);
  const lump = (id, along, size) => {
    const p = pipes[id];
    const m = new THREE.Mesh(new THREE.IcosahedronGeometry(size, 0), lambert("#f1fbff", { emissive: "#4d7f9e", flatShading: true }));
    m.position.copy(p.curve.getPointAt(uOf(p, along)));
    extras.add(m);
  };
  const flag = (id, along, lift, text, color = "#d0453a", dx = 0, dz = 0) => {
    const f = tag("flag3d", text);
    f.element.style.background = color;
    f.position.copy(pipes[id].curve.getPointAt(uOf(pipes[id], along))).add(V(dx, lift, dz));
    extras.add(f);
  };
  const truck = (id, along) => {
    const g = new THREE.Group(), at = pipes[id].curve.getPointAt(uOf(pipes[id], along));
    g.add(box(0.9, 0.5, 0.6, "#f4fbff", -0.2, 0.45, 0), box(0.45, 0.42, 0.6, "#f2a33a", 0.5, 0.4, 0));
    for (const [x, z] of [[-0.45, 0.32], [0.45, 0.32], [-0.45, -0.32], [0.45, -0.32]]) {
      const w = cylinder(0.17, 0.12, "#141b24", x, 0.17, z);
      w.rotation.x = Math.PI / 2;
      g.add(w);
    }
    g.position.set(at.x + 0.9, 0, at.z + 1);
    extras.add(g);
  };

  function showMarks(marks) {
    for (const o of [...extras.children]) {
      extras.remove(o);
      o.traverse((c) => { c.geometry?.dispose(); c.material?.dispose?.(); });
    }
    if (marks.C?.heaterBroken) flag("C", 0.35, 1.1, "✕ heater failed");
    if (marks.C?.boost) flag("C", 0.08, 1, "valve opened", "#1d7a52");
    if (marks.C?.crew) { flag("C", 0.35, 2, "crew sent", "#14335a"); truck("C", 0.35); }
    if (marks.C?.sensorDead) flag("C", 0.86, 0.3, "✕ sensor dead", undefined, 1.9, 0.4);
    for (const [id, m] of Object.entries(marks)) if (m.badge) id[0] === "H" ? flag(id, 0.5, 0, m.badge, undefined, -0.8, 1.7) : flag(id, 0.4, 1.1, m.badge);
    if (marks.H2?.plug) { lump("H2", 0.75, 0.55); flag("H2", 0.75, 0, "ice plug", "#14335a", 0.9, 2.6); }
    if (marks.H2?.crew) { flag("H2", 0.5, 0, "crew sent to clear it", "#14335a", 0, 4.3); truck("H2", 0.75); }
    if (marks.D?.plugPartial) { lump("D", 0.5, 0.3); flag("D", 0.5, 1.1, "ice still inside"); }
    if (marks.D?.pump) flag("D", 0.5, 1.1, "drained and clear", "#1d7a52");
  }

  // ---- data -> picture ----
  let data = null, on = false, onSince = 0, clock = 0, mapAge = 0;
  const shown = {}; // values currently drawn, eased toward the latest result
  const sample = (arr, along) => {
    const t = clamp(along) * BINS - 0.5, a = clamp(Math.floor(t), 0, BINS - 1), b = clamp(a + 1, 0, BINS - 1);
    return arr[a] + (arr[b] - arr[a]) * clamp(t - a);
  };

  function paintPipe(id) {
    const p = pipes[id], s = shown[id], pix = p.colors.image.data, fr = p.frost.image.data;
    for (let k = 0; k < 96; k++) {
      const u = (k + 0.5) / 96;
      const t = u < p.rise ? data.net[id].tIn : sample(s.temps, (u - p.rise) / (1 - p.rise));
      pix.set([...tempRgb(t), 255], k * 4);
      fr[k * 4] = on && t <= 0 && u <= p.fill ? 255 : 0;
    }
    p.colors.needsUpdate = p.frost.needsUpdate = true;
    for (let j = 0; j < 20; j++) {
      const along = (j + 0.5) / 20, at = p.curve.getPointAt(uOf(p, along));
      const t = sample(s.temps, along);
      const size = on && t <= 0 && p.fill > uOf(p, along) ? clamp(0.45 - t / 24, 0, 1.05) * (0.7 + ((j * 7) % 5) * 0.14) : 0;
      dummy.position.set(at.x, at.y - p.radius - 0.2 * size, at.z);
      dummy.rotation.set(Math.PI, 0, 0);
      dummy.scale.setScalar(size);
      dummy.updateMatrix();
      p.ice.setMatrixAt(j, dummy.matrix);
    }
    p.ice.instanceMatrix.needsUpdate = true;
  }

  function paintMap() {
    mapCtx.clearRect(0, 0, 1024, 512);
    for (const [id, p] of Object.entries(pipes)) {
      const s = shown[id];
      const wet = clamp(p.fill * 1.6 - 0.6);
      for (let b = 0; b < BINS; b++) {
        const along = (b + 0.5) / BINS;
        const amount = Math.sqrt(clamp(s.water[b] / 40));
        const standing = s.still && s.freeze[b] > 0 ? 0.22 : 0;
        const alpha = Math.max(amount * 0.3, standing) * wet;
        if (alpha > 0.02) blot(p.curve.getPointAt(uOf(p, along)), 0.5 + amount * 0.55, s.freeze[b], alpha);
      }
      const low = Math.floor(LOW_POINT[p.kind] * BINS);
      const pooled = s.still ? (s.freeze[low] > 0 ? 0.6 : 0) : Math.sqrt(clamp(s.pool / 2000));
      if (pooled * wet > 0.05) blot(lows[id].at, 0.9 + pooled * 0.8, s.freeze[low], 0.85 * pooled * wet);
    }
    mapTexture.needsUpdate = true;
  }

  function update(next) {
    const turned = next.pumpOn !== on;
    data = next;
    on = next.pumpOn;
    if (turned && on) onSince = clock;
    for (const [id, p] of Object.entries(pipes)) {
      const s = next.net[id];
      shown[id] ??= { temps: [...s.temps], water: [...s.water], freeze: [...s.freeze], pool: s.pool };
      shown[id].still = next.pumpOn && s.flow <= 0;
      p.speed = s.flow > 0 ? 0.7 + Math.sqrt(s.flow) / 7 : 0;
      p.coils.visible = s.heat > 0 || Boolean(next.marks[id]?.heaterBroken);
      p.coils.material.color.set(next.marks[id]?.heaterBroken ? "#6b7686" : "#ff7a2e");
      const dead = next.marks[id]?.sensorDead;
      p.sensor.led.material.color.set(dead ? "#ff4d42" : s.wall <= 0 ? "#5a9dff" : s.wall < SAFE_C ? "#ffc247" : "#6dffb5");
      const reading = dead ? (next.marks[id].reading ?? "no reading") : `${s.wall.toFixed(1)} °C`;
      p.sensor.label.innerHTML = `<i style="background:${dead ? "#8b96a8" : tempColor(s.wall)}"></i><b>${id}</b>`;
      p.sensor.label.append(reading);
      p.sensor.label.classList.toggle("dead", Boolean(dead));
    }
    for (const pu of [blower, sumpPump]) pu.lamp.material.color.set(on ? "#4dff9a" : "#ff5a4d");
    showMarks(next.marks);
    mapAge = 1;
  }

  // ---- animation ----
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let frame = 0, last = performance.now();
  function tick(now) {
    frame = requestAnimationFrame(tick);
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    clock += dt;
    controls.update();
    if (data) {
      const ease = still ? 1 : Math.min(1, dt * 2.2);
      let changed = false;
      for (const [id, p] of Object.entries(pipes)) {
        const s = data.net[id], v = shown[id];
        for (const key of ["temps", "water", "freeze"]) {
          s[key].forEach((target, b) => {
            const d = target - v[key][b];
            if (Math.abs(d) > 0.01) { v[key][b] += d * ease; changed = true; }
          });
        }
        v.pool += (s.pool - v.pool) * ease;
      }
      const all = { ...pipes, leach };
      leach.speed = 1.1;
      for (const [id, p] of Object.entries(all)) {
        const before = p.fill;
        // branches fill first; each header section starts once gas reaches its upstream joint
        const wait = p.kind === "header" ? pipes.A.len / FILL_SPEED : 0;
        if (on) p.fill = still ? 1 : Math.max(p.fill, clamp(((clock - onSince - wait) * FILL_SPEED) / p.len));
        else p.fill = still ? 0 : Math.max(0, p.fill - dt * 0.9);
        if (p.fill !== before) changed = true;
        p.fluid.visible = p.fill > 0;
        p.fluid.material.uniforms.fill.value = p.fill;
        if (on && !still) p.phase += dt * p.speed;
        p.fluid.material.uniforms.phase.value = p.phase;
        moveDrops(p);
      }
      if (changed || mapAge) {
        Object.keys(pipes).forEach(paintPipe);
        mapAge += dt;
        if (mapAge > 0.12) { paintMap(); mapAge = changed ? 0.001 : 0; }
      }
      for (const [id, low] of Object.entries(lows)) {
        const s = data.net[id], p = pipes[id], v = shown[id];
        const b = Math.floor(LOW_POINT[p.kind] * BINS);
        const level = on && p.fill > uOf(p, LOW_POINT[p.kind]) ? (s.flow > 0 ? clamp(s.pool / 2000, 0.08, 1) : 0.5) : 0;
        low.water.scale.y += (Math.max(0.001, level) - low.water.scale.y) * Math.min(1, dt * 1.5);
        low.water.position.y = (low.h * low.water.scale.y) / 2;
        low.water.material.color.set(v.freeze[b] > 0.5 ? "#e8f8ff" : "#2fa8ff");
        low.ring.visible = level > 0 && v.freeze[b] >= 0.5;
        low.ring.scale.setScalar(still ? 1 : 1 + 0.14 * Math.sin(clock * 4));
      }
    }
    for (const pu of [blower, sumpPump]) if (on && !still) pu.rotor.rotation.z -= dt * 9;
    flame.visible = on && leach.fill > 0 && pipes.H4.fill > 0.99 && data?.net.H4.flow > 0;
    glow.intensity = flame.visible ? 14 + Math.sin(clock * 17) * 3 : 0;
    flame.scale.y = still ? 1 : 1 + 0.12 * Math.sin(clock * 13) + 0.07 * Math.sin(clock * 29);
    renderer.render(scene, camera);
    labels.render(scene, camera);
  }

  // ---- sizing and clicks ----
  function resize() {
    const { clientWidth: w, clientHeight: h } = holder;
    if (!w || !h) return;
    renderer.setSize(w, h);
    labels.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    const dist = 39 * Math.max(1, 1.55 / camera.aspect);
    camera.position.copy(target).addScaledVector(view, dist);
    controls.minDistance = dist * 0.55;
    controls.maxDistance = dist * 1.25;
    controls.update();
  }
  const watcher = new ResizeObserver(resize);
  watcher.observe(holder);
  resize();

  const ray = new THREE.Raycaster(), pointer = new THREE.Vector2();
  const hitsPump = (e) => {
    const r = renderer.domElement.getBoundingClientRect();
    pointer.set(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2);
    ray.setFromCamera(pointer, camera);
    return ray.intersectObjects([blower.group, sumpPump.group], true).length > 0;
  };
  let press = null;
  const down = (e) => { press = [e.clientX, e.clientY]; };
  const up = (e) => {
    if (press && Math.hypot(e.clientX - press[0], e.clientY - press[1]) < 5 && hitsPump(e)) onPump();
    press = null;
  };
  const move = (e) => { renderer.domElement.style.cursor = hitsPump(e) ? "pointer" : "grab"; };
  renderer.domElement.addEventListener("pointerdown", down);
  renderer.domElement.addEventListener("pointerup", up);
  renderer.domElement.addEventListener("pointermove", move);

  frame = requestAnimationFrame(tick);

  function dispose() {
    cancelAnimationFrame(frame);
    watcher.disconnect();
    controls.dispose();
    scene.traverse((o) => {
      o.geometry?.dispose();
      for (const m of [o.material].flat().filter(Boolean)) { m.map?.dispose(); m.dispose(); }
    });
    renderer.dispose();
    renderer.forceContextLoss();
    renderer.domElement.remove();
    labels.domElement.remove();
  }

  return { update, dispose };
}
