import {Interior,type InteriorProps} from './spatial/Interior'
import { Component, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Environment, Lightformer, OrbitControls, useGLTF } from '@react-three/drei';
import {
  ACESFilmicToneMapping, BufferAttribute, BufferGeometry, Color, DoubleSide, Float32BufferAttribute, InstancedMesh,
  MathUtils, Mesh, MeshStandardMaterial, ShaderMaterial, Vector3, type WebGLRenderer,
} from 'three';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import type { PipeAsset, PipeFrame } from './scenario';

export type SectionView = 'cutaway' | 'transparent' | 'cross-section';
export type Overlay = 'flow' | 'temperature' | 'pressure' | 'ice';

export interface FrameStats {
  renderer: string;
  drawCalls: number;
  triangles: number;
}

interface SceneProps {
  spatial?:InteriorProps;
  asset: PipeAsset;
  frame: PipeFrame;
  time: number;
  view: SectionView;
  overlay: Overlay;
  playing: boolean;
  onReady?: (stats: FrameStats) => void;
  onRenderFrame?: () => void;
}

const defaultDpr: [number, number] = [1, 1.5];
const modelUrl = `${import.meta.env.BASE_URL}models/branch-a.glb`;
const sectionEnd = .321;
const home = new Vector3(.045, .17, 1.04);
const profileHalfLength = .30;

function applyGrain(material: MeshStandardMaterial, strength: number) {
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 grainPosition;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\ngrainPosition = position;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 grainPosition;')
      .replace('#include <roughnessmap_fragment>', `
        #include <roughnessmap_fragment>
        vec3 grainCell = floor(grainPosition * vec3(960.0, 1800.0, 1800.0));
        vec3 grainHash = fract(grainCell * vec3(0.1031, 0.11369, 0.13787));
        grainHash += dot(grainHash, grainHash.yzx + 19.19);
        float grain = fract((grainHash.x + grainHash.y) * grainHash.z);
        diffuseColor.rgb *= 1.0 + (grain - 0.5) * ${strength.toFixed(3)};
        roughnessFactor = clamp(roughnessFactor + (grain - 0.5) * 0.065, 0.16, 0.85);
      `);
  };
  material.customProgramCacheKey = () => `winterguard-grain-${strength}`;
}

function meshFor(scene: GLTF['scene'], name: string) {
  const found = scene.getObjectByName(name);
  if (!(found instanceof Mesh)) throw new Error(`Missing pipe part: ${name}`);
  return found;
}

function PipeHardware({ view, overlay, frame, asset }: Pick<SceneProps, 'view' | 'overlay' | 'frame' | 'asset'>) {
  const { scene } = useGLTF(modelUrl);
  const parts = useMemo(() => {
    const copy = scene.clone();
    const materials = new Map<MeshStandardMaterial, MeshStandardMaterial>();
    copy.traverse((object) => {
      if (!(object instanceof Mesh) || !(object.material instanceof MeshStandardMaterial)) return;
      const original = object.material;
      let material = materials.get(original);
      if (!material) {
        material = original.clone();
        applyGrain(material, original.metalness > .5 ? .11 : .17);
        materials.set(original, material);
      }
      object.material = material;
    });
    const outer=.1*asset.outerDiameterM/asset.innerDiameterM
    const originalShells=['FullShell','CutawayShell','Inlet','Outlet']
    for(const name of originalShells){
      const mesh=meshFor(copy,name)
      mesh.geometry=mesh.geometry.clone()
      const p=mesh.geometry.attributes.position
      for(let i=0;i<p.count;i++){
        const r=Math.hypot(p.getY(i),p.getZ(i))
        const factor=(.1+(r-.1)*(outer-.1)/.01)/r
        p.setY(i,p.getY(i)*factor)
        p.setZ(i,p.getZ(i)*factor)
      }
      mesh.geometry.computeVertexNormals()
    }
    const fasteners = copy.children.filter((object): object is Mesh =>
      object instanceof Mesh && object.name.startsWith('Fastener_'));
    if (fasteners.length) {
      const { geometry, material } = fasteners[0];
      const instances = new InstancedMesh(geometry, material, fasteners.length);
      fasteners.forEach((fastener, index) => {
        fastener.updateMatrix();
        instances.setMatrixAt(index, fastener.matrix);
        copy.remove(fastener);
      });
      instances.computeBoundingSphere();
      copy.add(instances);
    }
    const full = meshFor(copy, 'FullShell');
    full.material = (full.material as MeshStandardMaterial).clone();
    applyGrain(full.material as MeshStandardMaterial, .17);
    const cut = meshFor(copy, 'CutawayShell');
    cut.material = (cut.material as MeshStandardMaterial).clone();
    applyGrain(cut.material as MeshStandardMaterial, .17);
    return { copy, full, cut, materials, originalShells };
  }, [scene,asset.innerDiameterM,asset.outerDiameterM]);

  useEffect(() => () => {
    parts.originalShells.forEach(name=>meshFor(parts.copy,name).geometry.dispose());
    parts.copy.traverse((object) => { if (object instanceof InstancedMesh) object.dispose(); });
    for (const material of parts.materials.values()) material.dispose();
    (parts.full.material as MeshStandardMaterial).dispose();
    (parts.cut.material as MeshStandardMaterial).dispose();
  }, [parts]);

  useEffect(() => {
    parts.full.visible = view === 'transparent';
    parts.cut.visible = view === 'cutaway';
    const shell = parts.full.material as MeshStandardMaterial;
    const cut = parts.cut.material as MeshStandardMaterial;
    shell.transparent = true;
    shell.opacity = .18;
    shell.depthWrite = false;
    shell.roughness = .18;
    shell.color.set('#75a2bc');
    const temperature = frame.observation.wall_c;
    const pressure = frame.observation.pressure_gauge_pa;
    const typeColor = overlay === 'temperature' && temperature !== null
      ? new Color('#5870b1').lerp(new Color('#c48258'), MathUtils.clamp((temperature + 7) / 14, 0, 1))
      : overlay === 'pressure' && pressure !== null
        ? new Color('#44637e').lerp(new Color('#ad8063'), MathUtils.clamp((pressure + 500) / 400, 0, 1))
        : new Color('#303b49');
    if (overlay === 'temperature' || overlay === 'pressure') shell.color.copy(typeColor);
    cut.color.copy(typeColor);
  }, [parts, view, overlay, frame]);

  return <primitive object={parts.copy} dispose={null} />;
}

function deterministicNoise(a: number, b: number) {
  const value = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
  return value - Math.floor(value);
}

interface IceShape {
  x: number;
  angle: number;
  length: number;
  arc: number;
  height: number;
}

const iceShapes: readonly IceShape[] = [
  { x: -.025, angle: 1.81, length: .45, arc: 1.42, height: .091 },
  { x: .085, angle: 1.33, length: .22, arc: .70, height: .113 },
  { x: .036, angle: 4.55, length: .37, arc: 1.08, height: .087 },
  { x: .159, angle: 4.31, length: .22, arc: .84, height: .063 },
];

function icePatch(shape: IceShape, radius: number, growth: number, crossSection: boolean) {
  const columns = 36;
  const rows = 13;
  const positions: number[] = [];
  const colors: number[] = [];
  const indices: number[] = [];
  const tint = new Color();
  const iceBlue = new Color('#537c96');
  const iceWhite = new Color('#a8c4d4');
  for (let row = 0; row <= rows; row++) {
    const v = row / rows;
    for (let col = 0; col <= columns; col++) {
      const u = crossSection ? .5 - shape.x / shape.length : col / columns;
      if (u < 0 || u > 1) return new BufferGeometry();
      const tuft = deterministicNoise(col + shape.x * 20, row);
      const coarse = Math.sin(u * 15 + v * 7) * Math.sin(v * 11 - u * 6);
      const footprint = Math.pow(Math.sin(Math.PI * u), .58);
      const dome = footprint * Math.pow(Math.sin(Math.PI * v), .73);
      const thickness = shape.height * growth * dome * (.89 + coarse * .30 + tuft * .29);
      const rim = radius - .0012;
      const r = rim - thickness * (crossSection ? col / columns : 1);
      const scatter = Math.sin(v * 21 + u * 11) * .007 + Math.sin(v * 39) * .003;
      const x = crossSection ? .001 : shape.x + (u - .5) * shape.length + scatter * footprint;
      const angle = shape.angle + (v - .5) * shape.arc * (.23 + .77 * footprint)
        + Math.sin(17 * u + 4 * v) * .09 * footprint;
      positions.push(x, Math.sin(angle) * r, Math.cos(angle) * r);
      tint.copy(iceBlue).lerp(iceWhite, .43 + tuft * .53);
      colors.push(tint.r, tint.g, tint.b);
      if (row < rows && col < columns) {
        const i = row * (columns + 1) + col;
        indices.push(i, i + 1, i + columns + 1, i + 1, i + columns + 2, i + columns + 1);
      }
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(positions, 3));
  geometry.setAttribute('color', new Float32BufferAttribute(colors, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

function Ice({ mass, radius, section, highlight }: {
  mass: number | null; radius: number; section: boolean; highlight: boolean;
}) {
  // The shape and scale are illustrative, never a conversion to obstruction.
  const growth = Math.min(1, (mass ?? 0) / 1.63);
  const geometry = useMemo(
    () => growth ? iceShapes.map((piece) => icePatch(piece, radius, growth, section)) : [],
    [growth, radius, section],
  );
  useEffect(() => () => geometry.forEach((piece) => piece.dispose()), [geometry]);
  const material = useMemo(() => {
    const ice = new MeshStandardMaterial({
      vertexColors: true, color: highlight ? '#c8eeff' : '#e5f5ff', side: DoubleSide,
      roughness: .32, metalness: .18, emissive: '#1c4260', emissiveIntensity: .25,
    });
    applyGrain(ice, .16);
    return ice;
  }, [highlight]);
  useEffect(() => () => material.dispose(), [material]);
  return <group>{geometry.map((piece) => <mesh key={piece.uuid} geometry={piece} material={material} />)}</group>;
}

function poolShape(radius: number, depth: number, slope: number, crossSection: boolean) {
  const positions: number[] = [];
  const indices: number[] = [];
  const count = 44;
  if (crossSection) {
    const y = depth - radius;
    const angle = Math.acos(MathUtils.clamp(-y / radius, -1, 1));
    positions.push(.003, y, 0);
    for (let i = 0; i <= count; i++) {
      const point = (i / count * 2 - 1) * angle;
      positions.push(.003, -radius * Math.cos(point), radius * Math.sin(point));
      if (i < count) indices.push(0, i + 1, i + 2);
    }
    const section = new BufferGeometry();
    section.setAttribute('position', new Float32BufferAttribute(positions, 3));
    section.setIndex(indices);
    section.computeVertexNormals();
    return section;
  }
  const length = Math.min(profileHalfLength, depth / Math.max(slope, .01));
  for (let i = 0; i <= count; i++) {
    const x = (i / count * 2 - 1) * length;
    // Straightened bore: level water in the laid-out profile appears shallower toward each shoulder.
    const localDepth = MathUtils.clamp(depth - Math.abs(x) * slope, 0, radius * 1.6);
    const y = localDepth - radius + .001;
    const width = Math.sqrt(Math.max(0, radius ** 2 - y ** 2)) * .982;
    positions.push(x, y, -width, x, y, width);
    if (i !== count) indices.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 1, i * 2 + 3, i * 2 + 2);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

const fluidVertex = `
  varying vec3 fluidPosition;
  void main() {
    fluidPosition = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }`;

function Condensate({ radius, depth, slope, time, section }: {
  radius: number; depth: number | null; slope: number; time: number; section: boolean;
}) {
  const geometry = useMemo(() => depth && depth > .001 ? poolShape(radius, depth, slope, section) : null,
    [radius, depth, slope, section]);
  useEffect(() => () => geometry?.dispose(), [geometry]);
  const material = useMemo(() => new ShaderMaterial({
    side: DoubleSide, transparent: true, depthWrite: false, uniforms: { time: { value: 0 } },
    vertexShader: fluidVertex,
    fragmentShader: `
      varying vec3 fluidPosition;
      uniform float time;
      void main() {
        vec2 p = fluidPosition.xz;
        float ripples = sin(p.x * 126.0 + sin(p.y * 218.0) + time * 2.0)
          * sin(p.y * 278.0 + p.x * 39.0 - time * 1.1);
        float glints = pow(max(0.0, ripples), 9.0);
        vec3 color = mix(vec3(0.012, 0.09, 0.15), vec3(0.23, 0.55, 0.72), 0.25 + glints * 0.65);
        gl_FragColor = vec4(color, 0.92);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  }), []);
  useEffect(() => () => material.dispose(), [material]);
  useFrame(() => { material.uniforms.time.value = time; });
  return geometry && <mesh geometry={geometry} material={material} renderOrder={2} />;
}

function tracerGeometry(radius: number, growth: number) {
  const vertices: number[] = [];
  const uv: number[] = [];
  const indices: number[] = [];
  const steps = 100;
  for (let line = 0; line < 7; line++) {
    for (let step = 0; step <= steps; step++) {
      const t = step / steps;
      const x = (t - .5) * sectionEnd * 2;
      const pinch = Math.exp(-((x - .025) ** 2) / .014);
      const spread = (line - 3) * radius * .185 * (1 - .65 * growth * pinch);
      const y = spread - growth * .012 * pinch + Math.sin(t * 7 + line * .64) * .003;
      const z = .042 + Math.cos(line * 1.23) * .022 - growth * pinch * .01;
      const thickness = .00115;
      const i = vertices.length / 3;
      vertices.push(x, y - thickness, z, x, y + thickness, z);
      uv.push(t, 0, t, 1);
      if (step !== steps) indices.push(i, i + 2, i + 1, i + 1, i + 2, i + 3);
    }
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(vertices), 3));
  geometry.setAttribute('uv', new BufferAttribute(new Float32Array(uv), 2));
  geometry.setIndex(indices);
  return geometry;
}

function Tracers({ flow, ice, radius, time, highlight }: {
  flow: number | null; ice: number | null; radius: number; time: number; highlight: boolean;
}) {
  const growth = Math.min(1, (ice ?? 0) / 1.63);
  const geometry = useMemo(() => tracerGeometry(radius, growth), [radius, growth]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  const material = useMemo(() => new ShaderMaterial({
    transparent: true, depthWrite: false, side: DoubleSide,
    uniforms: { time: { value: 0 }, signedFlow: { value: 0 }, opacity: { value: 1 } },
    vertexShader: `
      varying vec2 tracerUV;
      void main() {
        tracerUV = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragmentShader: `
      varying vec2 tracerUV;
      uniform float time;
      uniform float signedFlow;
      uniform float opacity;
      void main() {
        float pulse = fract(tracerUV.x * 3.7 - time * signedFlow * 0.054);
        float bright = smoothstep(0.55, 0.95, pulse);
        float edge = smoothstep(0.0, 0.15, tracerUV.y) * (1.0 - smoothstep(0.85, 1.0, tracerUV.y));
        vec3 teal = mix(vec3(0.012, 0.53, 0.68), vec3(0.13, 1.38, 1.6), bright);
        gl_FragColor = vec4(teal, edge * (0.44 + bright * 0.54) * opacity);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }`,
  }), []);
  useEffect(() => () => material.dispose(), [material]);
  useFrame(() => {
    material.uniforms.time.value = time;
    material.uniforms.signedFlow.value = flow ?? 0;
    material.uniforms.opacity.value = highlight ? 1 : .33;
  });
  return flow === null || flow === 0 ? null : <mesh geometry={geometry} material={material} renderOrder={4} />;
}

function crossRing(inner: number, outer: number) {
  const ring = new BufferGeometry();
  const vertices: number[] = [];
  const indices: number[] = [];
  const steps = 96;
  for (let i = 0; i <= steps; i++) {
    const angle = i / steps * Math.PI * 2;
    vertices.push(0, Math.sin(angle) * inner, Math.cos(angle) * inner,
      0, Math.sin(angle) * outer, Math.cos(angle) * outer);
    if (i < steps) indices.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 1, i * 2 + 3, i * 2 + 2);
  }
  ring.setAttribute('position', new Float32BufferAttribute(vertices, 3));
  ring.setIndex(indices);
  ring.computeVertexNormals();
  return ring;
}

function CrossRing({ inner, outer }: { inner: number; outer: number }) {
  const geometry = useMemo(() => crossRing(inner, outer), [inner, outer]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return <mesh geometry={geometry}>
    <meshStandardMaterial color="#596879" roughness={.48} metalness={.32} side={DoubleSide} />
  </mesh>;
}

function CameraRig({ asset, view }: Pick<SceneProps, 'asset' | 'view'>) {
  const { camera, size } = useThree();
  const previous = useRef('');
  useFrame(() => {
    const key = `${view === 'cross-section'}-${size.width}-${size.height}`;
    if (previous.current === key) return;
    previous.current = key;
    if (!('fov' in camera)) return;
    const fov = camera.fov as number;
    const aspect = size.width / Math.max(size.height, 1);
    const fit = asset.inspectionLengthM / (aspect * Math.tan(MathUtils.degToRad(fov / 2)) * 2);
    camera.position.copy(view === 'cross-section' ? new Vector3(.61, .045, .018)
      : home.clone().setLength(Math.max(.83, fit / .90)));
    camera.lookAt(0, 0, 0);
  });
  return <OrbitControls makeDefault enablePan enableDamping dampingFactor={.12}
    minDistance={view === 'cross-section' ? .34 : .62} maxDistance={3.4} />;
}

function getRenderer(gl: WebGLRenderer) {
  const context = gl.getContext();
  const extension = context.getExtension('WEBGL_debug_renderer_info');
  return extension ? String(context.getParameter(extension.UNMASKED_RENDERER_WEBGL)) : 'WebGL renderer';
}

function RenderStats({ onReady, onRenderFrame }: Pick<SceneProps, 'onReady' | 'onRenderFrame'>) {
  useFrame(() => onRenderFrame?.());
  const { gl } = useThree();
  useEffect(() => {
    if (!onReady) return;
    const id = window.setTimeout(() => {
      onReady({
        renderer: getRenderer(gl),
        drawCalls: gl.info.render.calls,
        triangles: gl.info.render.triangles,
      });
    }, 350);
    return () => window.clearTimeout(id);
  }, [gl, onReady]);
  return null;
}

class SceneBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? <p className="wg-render-message" role="status">3D rendering unavailable. Readings and playback remain available.</p>
      : this.props.children;
  }
}

export function supportsWebGL() {
  try {
    const context = document.createElement('canvas').getContext('webgl2');
    context?.getExtension('WEBGL_lose_context')?.loseContext();
    return Boolean(context);
  } catch {
    return false;
  }
}

export function PipeScene({ spatial, asset, frame, time, view, overlay, playing, onReady, onRenderFrame }: SceneProps) {
  const [webgl] = useState(supportsWebGL);
  const [software, setSoftware] = useState(false);
  const radius = spatial ? .1 : asset.innerDiameterM / 2;
  const section = view === 'cross-section';
  const slope = Math.abs((asset.profileM[1][1] - asset.profileM[0][1]) / (asset.profileM[1][0] - asset.profileM[0][0]));
  if (!webgl) return <p className="wg-render-message" role="status">WebGL 2 is unavailable. Readings and playback remain available.</p>;
  return <SceneBoundary>
    <Canvas camera={{ position: home.toArray(), fov: 29, near: .015, far: 15 }}
      frameloop={playing ? 'always' : 'demand'} dpr={software && playing ? .60 : defaultDpr}
      onCreated={({ gl }) => setSoftware(/swiftshader|llvmpipe|software raster/i.test(getRenderer(gl)))}
      gl={{ alpha: true, antialias: true, toneMapping: ACESFilmicToneMapping }}>
      <ambientLight intensity={.52} />
      <directionalLight position={[.25, .45, .9]} color="#e8edf6" intensity={2.2} />
      <directionalLight position={[-.35, -.25, 1]} color="#83b9ec" intensity={.65} />
      <Suspense fallback={null}>
        <Environment resolution={128} frames={1} environmentIntensity={1.1}>
          <Lightformer intensity={4.0} position={[0, 1.5, .8]} rotation={[-Math.PI / 3, 0, 0]} scale={[3.8, .85, 1]} color="#e7edf7" />
          <Lightformer intensity={2} position={[-1.5, .2, .7]} rotation={[0, -Math.PI / 2.5, 0]} scale={[1.6, 1.7, 1]} color="#a9c7ed" />
          <Lightformer intensity={3.2} position={[1.4, .65, -.55]} rotation={[0, Math.PI / 1.8, 0]} scale={[2, .48, 1]} color="#ffead6" />
          <Lightformer intensity={.75} position={[0, -.75, 1]} rotation={[.7, 0, 0]} scale={[2.6, 1.6, 1]} color="#73a4c3" />
        </Environment>
        {section ? <CrossRing inner={radius} outer={spatial ? .1*asset.outerDiameterM/asset.innerDiameterM : asset.outerDiameterM / 2} />
          : <PipeHardware asset={asset} view={view} overlay={overlay} frame={frame} />}
        {spatial ? <Interior {...spatial} section={section}/> : <>
        <Ice mass={frame.iceMassKg} radius={radius} section={section} highlight={overlay === 'ice'} />
        <Condensate depth={frame.observation.pool_depth_m} radius={radius} slope={slope} time={time} section={section} />
        {!section && <Tracers flow={frame.observation.dry_flow_actual_m3h} ice={frame.iceMassKg}
          radius={radius} time={time} highlight={overlay === 'flow'} />}
        </>}
        <RenderStats onReady={onReady} onRenderFrame={onRenderFrame} />
      </Suspense>
      <CameraRig asset={asset} view={view} />
    </Canvas>
  </SceneBoundary>;
}
