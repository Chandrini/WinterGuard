import { Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls, Html, Environment, Lightformer } from '@react-three/drei';
import type { OrbitControls as Controls } from 'three-stdlib';
import * as THREE from 'three';
import { Crosshair, RotateCcw } from 'lucide-react';
import { Ground } from '../landfill/Ground';
import { assets, focus, type Asset, type Point } from '../landfill/site';
import { build } from '../landfill/equipment';

interface Selection {
  selected: Asset;
  onPick: (id: string) => void;
  intro: boolean;
  onReady: () => void;
  incident: boolean;
}

// Use the twin's registry and meshes directly. Do not instantiate the Lab solver or timeline.
function Equipment({ asset, active, onPick }: {
  asset: Asset; active: boolean; onPick: Selection['onPick'];
}) {
  const group = useMemo(() => build(asset), [asset]);
  useLayoutEffect(() => {
    for (const child of group.children) {
      const material = (child as THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>).material;
      material.emissive.set(active ? 0x945419 : 0);
    }
  }, [group, active]);
  useEffect(() => () => {
    for (const child of group.children) {
      if (child instanceof THREE.Mesh) {
        child.geometry.dispose();
        child.material.dispose();
      }
    }
  }, [group]);
  return <primitive object={group} onClick={(event: {delta: number; stopPropagation(): void}) => {
    event.stopPropagation();
    if (event.delta < 5) onPick(asset.id);
  }} />;
}

interface View {
  surface: boolean;
  focusAsset?: Asset;
}

function Camera({ view, intro, reveal, finish }: {
  view: View; intro: boolean; reveal: () => void; finish: () => void;
}) {
  const { camera, size, invalidate } = useThree();
  const controls = useRef<Controls>(null);
  const start = useRef<number | null>(null);
  const revealed = useRef(false);
  const complete = useRef(false);
  function frame(progress: number) {
    const control = controls.current;
    if (!control) return;
    const selected = view.focusAsset;
    const target: Point = selected ? (selected.id === 'header' ? [7, -2, 0] : focus(selected)) :
      [0, 1 - progress * 3.1, -12 + 11 * progress];
    const w = selected ? (selected.id === 'header' ? 18 : 12) : 41 - 1.4 * progress;
    const h = selected ? 12 : 34 - 11 * progress;
    camera.zoom = Math.min(size.width / w, size.height / h);
    control.target.set(...target);
    camera.position.set(target[0] + 11 * (1 - progress), target[1] + 56 - 45 * progress, target[2] + 26 + 30 * progress);
    camera.updateProjectionMatrix();
    control.update();
  }
  useLayoutEffect(() => {
    if (!intro) frame(view.surface ? 0 : 1);
    invalidate();
  }, [size.width, size.height, view, intro]);
  useFrame(() => {
    if (!intro || complete.current) return;
    const now = performance.now();
    if (start.current === null) start.current = now;
    const t = THREE.MathUtils.smoothstep(now - start.current, 220, 2950);
    frame(t);
    if (t > 0.48 && !revealed.current) {
      revealed.current = true;
      reveal();
    }
    if (t >= 1) {
      complete.current = true;
      finish();
    } else invalidate();
  });
  return <OrbitControls ref={controls} makeDefault enabled={!intro} enableDamping={false}
    minPolarAngle={0.2} maxPolarAngle={Math.PI / 2} minAzimuthAngle={-1.2} maxAzimuthAngle={1.2}
    minZoom={3} maxZoom={230} />;
}

export default function FacilityViewport({ selected, onPick, intro, onReady, incident }: Selection) {
  const [view, setView] = useState<View>({surface: intro});
  const show = (surface = false, focusAsset?: Asset) => setView({surface, focusAsset});
  const finish = () => { show(); onReady(); };
  const target: Point = selected.id === 'header' ? [7, -2.55, 1] : focus(selected);
  const visible = !view.surface || !selected.buried;
  useEffect(() => {
    if (!intro && (view.focusAsset || (view.surface && selected.buried))) show(false, view.focusAsset ? selected : undefined);
  }, [selected]);
  return <>
    <Canvas orthographic camera={{position: [0, 8, 55], near: 0.1, far: 180}} shadows
      gl={{antialias: true, alpha: true}} dpr={[1, 1.5]} frameloop="demand"
      onCreated={({gl}) => gl.domElement.addEventListener('webglcontextlost', onReady, {once: true})}>
      <Suspense fallback={null}>
        <fog attach="fog" args={['#c7d7e4', 69, 124]} />
        <hemisphereLight args={['#e0efff', '#f2dbb4', 1.2]} />
        <directionalLight castShadow position={[-22, 30, 19]} intensity={2.25} color="#fff2de"
          shadow-mapSize={[2048, 2048]} shadow-normalBias={0.024} shadow-bias={-0.00014}
          shadow-camera-left={-27} shadow-camera-right={27} shadow-camera-top={27} shadow-camera-bottom={-27}
          shadow-camera-far={105} />
        <Environment resolution={64}>
          <Lightformer position={[0, 5, 0]} rotation={[Math.PI/2, 0, 0]} scale={[18, 18, 1]} intensity={2.2} />
          <Lightformer position={[-4, 1, 6]} scale={[3, 12, 1]} intensity={4} />
        </Environment>
        <Ground surface={view.surface} dim={false} />
        {assets.map(asset => <Equipment key={asset.id} asset={asset} active={!intro && selected === asset}
          onPick={id => { if (!intro) onPick(id); }} />)}
        <Camera view={view} intro={intro} reveal={() => show()} finish={finish} />
        {!intro && visible && <Html position={target} center zIndexRange={[2, 1]} style={{pointerEvents:'none'}}>
          <div className="callout">{selected.name}{incident && ' · Alert'}</div>
        </Html>}
      </Suspense>
    </Canvas>
    <div className="view-controls">
      {intro ? <button onClick={finish}>Skip intro</button> : <>
        <button aria-pressed={!view.surface} onClick={() => show()}>Cutaway</button>
        <button aria-pressed={view.surface} onClick={() => show(true)}>Surface</button>
        <button aria-label="Focus asset" title="Focus asset" onClick={() => show(false, selected)}><Crosshair size={16} /></button>
        <button aria-label="Reset view" title="Reset view" onClick={() => show()}><RotateCcw size={16} /></button>
      </>}
    </div>
    <div className="caption">{intro ? 'Entering facility…' : view.surface ? 'Surface · drag to orbit' : 'Illustrative section · not to scale'}</div>
  </>;
}
