import {useMemo,useEffect} from 'react'
import {useFrame,useThree} from '@react-three/fiber'
import {FrontSide,BufferGeometry,DataTexture,FloatType,Float32BufferAttribute,RGBAFormat,ShaderMaterial} from 'three'
import type {SpatialRun,Snapshot} from './model'
import {gaussian,particlePoint,sample,scaleValue,type Field} from './passage'

export interface InteriorProps {
  run:SpatialRun; frame:Snapshot; index:number; field:Field|'flow'; range:number[]
  quality:number; clock:{current:number}; showParticles:boolean; slice:boolean
}
const vertexShader=`
varying vec3 point;
varying vec3 eye;
void main(){
  point=position;
  eye=(inverse(modelMatrix)*vec4(cameraPosition,1.)).xyz;
  gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
}`
// Entry/exit ray integration inside the selected bore. RGBA encodes local
// ice radius, ice surface, water surface and normalized scalar.
const fragmentShader=`
varying vec3 point;
varying vec3 eye;
uniform sampler2D passage;
uniform float halfLength;
uniform bool fieldOn;
uniform bool section;
uniform bool wall;
uniform int steps;
vec4 profile(float x){
  float p=clamp(x/(2.*halfLength)+.5,0.,1.)*255.;
  int i=int(floor(p));
  return mix(texelFetch(passage,ivec2(i,0),0),texelFetch(passage,ivec2(min(i+1,255),0),0),fract(p));
}
// Continuous object-space noise. No time seed or frame-dependent dithering.
float hash3(vec3 p){
  p=fract(p*.1031);
  p+=dot(p,p.yzx+33.33);
  return fract((p.x+p.y)*p.z);
}
float crystal(vec3 p){
  vec3 i=floor(p), f=fract(p);
  f=f*f*(3.-2.*f);
  return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),f.x),
                 mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),f.x),
                 mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),f.x),f.y),f.z);
}
vec3 ramp(float x){
  return mix(mix(vec3(.053,.067,.47),vec3(.016,.62,.61),min(1.,2.*x)),vec3(1.,.78,.31),max(0.,2.*x-1.));
}
void main(){
  vec3 ray=normalize(point-eye);
  vec3 extent=vec3(halfLength,.1,.1);
  vec3 farPoint=max((-extent-eye)/ray,(extent-eye)/ray);
  float start=length(point-eye);
  float ds=(min(min(farPoint.x,farPoint.y),farPoint.z)-start)/float(steps);
  vec4 sum=vec4(0.);
  for(int k=0;k<96;k++){
    if(k>=steps || sum.a>.98) break;
    vec3 p=eye+ray*(start+(float(k)+.5)*ds);
    float d=length(p.yz);
    if(d>.1) continue;
    vec4 state=profile(p.x);

    float rough=0.;
    if(!section && state.y>-.0999 && state.y<.0999 && abs(p.y-state.y)<.01){
      rough=(crystal(vec3(p.x,0.,p.z)*112.)-.5)*min(.009,.45*(state.y+.1));
      state.z+=rough;
    }
    bool ice=d>state.x || p.y<state.y+rough;
    bool liquid=!ice && p.y<state.z;
    vec3 color=vec3(0.);
    float alpha=0.;
    if(ice){
      float grain=crystal(p*118.);
      float frost=crystal(p*336.+grain);
      float light=clamp(.49+1.18*(grain-.5)+.51*(frost-.5)+p.y*2.,0.,1.);
      color=mix(vec3(.044,.145,.235),vec3(.77,.91,1.),light);
      color+=smoothstep(.71,.89,frost)*.22;
      alpha=1.-exp(-ds*(88.+grain*107.));
    } else if(liquid){
      color=vec3(.012,.19,.38)+.15*pow(abs(sin(p.z*120.+p.x*55.)),12.);
      alpha=1.-exp(-ds*32.);
    }
    if(fieldOn && state.w>=0. && (wall ? d>.095 : !liquid && !ice)){
      color=ramp(state.w);
      alpha=1.-exp(-ds*(wall?170.:8.));
    }
    if(section && alpha>0.) alpha=.96;
    sum.rgb+=(1.-sum.a)*alpha*color;
    sum.a+=(1.-sum.a)*alpha;
  }
  if(sum.a<.01) discard;
  gl_FragColor=vec4(sum.rgb/sum.a,sum.a);
  #include <colorspace_fragment>
}`
export function Interior(props:InteriorProps & {section:boolean}){
  const {run,frame,index,field,range,quality,section,slice}=props
  const invalidate=useThree(state=>state.invalidate)
  useEffect(()=>{invalidate()})
  const scale=run.config.diameterM/.2
  const halfLength=section?.002:.321
  const texture=useMemo(()=>{
    const data=new Float32Array(256*4)
    const map=new DataTexture(data,256,1,RGBAFormat,FloatType)
    return map
  },[])
  const material=useMemo(()=>new ShaderMaterial({
    uniforms:{passage:{value:texture},halfLength:{value:0},fieldOn:{value:false},
      wall:{value:false},section:{value:false},steps:{value:40}},
    vertexShader,fragmentShader,side:FrontSide,transparent:true,depthWrite:false,
  }),[texture])
  useEffect(()=>()=>{texture.dispose();material.dispose()},[texture,material])
  const center=run.edge.distance[index]
  const values=useMemo(()=>field==='flow'?null:frame.values[field].map((_,i)=>
    scaleValue(field,gaussian(frame.values[field],frame.values.areaM2,i,run.config.bandwidthM/run.dx))),
    [field,frame,run])
  const thin=section||slice
  const length=thin?.002:halfLength
  for(let i=0;i<256;i++){
    const s=center+(i/255*2-1)*length*scale
    const {r,floor,level}=sample(run,frame,s)
    const j=Math.min(run.config.cells-1,Math.max(0,Math.floor(s/run.dx)))
    const local=Math.max(0,Math.min(run.config.cells-1,s/run.dx-.5))
    const lo=Math.floor(local),hi=Math.ceil(local)
    const scalar=values && Number.isFinite(values[j])
      ? values[lo]+(values[hi]-values[lo])*(local-lo) : NaN
    const t=Number.isFinite(scalar)?(scalar-range[0])/(range[1]-range[0]||1):-1
    texture.image.data.set([r/scale,floor/scale,level/scale,t],i*4)
  }
  texture.needsUpdate=true
  const u=material.uniforms
  u.halfLength.value=length
  u.fieldOn.value=field!=='flow'
  u.wall.value=field==='wallC'
  u.section.value=thin
  u.steps.value=thin?4:[20,48,88][quality]
  if(!Number.isFinite(frame.values.fraction[index]))return null
  return <>
    <mesh material={material} renderOrder={2}><boxGeometry args={[2*length,.2,.2]}/></mesh>
    {!thin && props.showParticles && <Cloud {...props}/>}
  </>
}

function Cloud({run,frame,index,clock,quality,field}:InteriorProps){
  const c=run.config
  const count=Math.min(c.particles,[1100,5000,20000][quality])
  const cloud=useMemo(()=>{
    let seed=c.seed
    function random(){
      seed=(Math.imul(seed,1664525)+1013904223)>>>0
      return seed/4294967296
    }
    const samples=Float32Array.from({length:count*4},random)
    const geometry=new BufferGeometry()
    geometry.setAttribute('position',new Float32BufferAttribute(new Float32Array(count*3),3))
    geometry.setAttribute('fade',new Float32BufferAttribute(new Float32Array(count),1))
    return {geometry,samples}
  },[c,count])
  useEffect(()=>()=>cloud.geometry.dispose(),[cloud])
  const scale=c.diameterM/.2
  const path=useMemo(()=>{
    const positions=new Float64Array(129)
    const transit=new Float64Array(129)
    const origin=run.edge.distance[index]
    for(let i=0;i<=128;i++){
      const x=(i/128-.5)*.638
      positions[i]=x
      if(i){
        const velocity=Math.abs(sample(run,frame,origin+x*scale).speed)
        transit[i]=transit[i-1]+.638*scale/(128*Math.max(.0001,velocity))
      }
    }
    return {positions,transit,origin}
  },[run,frame,index,scale])

  // Integrate complete snapshot windows once. Multiplying all elapsed time
  // by the latest velocity would teleport the entire cloud on every change.
  const phases=useMemo(()=>{
    const turns=new Float64Array(run.frames.length)
    const origin=run.edge.distance[index]
    for(let t=1;t<turns.length;t++){
      const previous=run.frames[t-1]
      let transit=0
      for(let j=1;j<=128;j++){
        const speed=sample(run,previous,origin+(j/128-.5)*.638*scale).speed
        transit+=.638*scale/(128*Math.max(.0001,Math.abs(speed)))
      }
      turns[t]=turns[t-1]+(previous.flowM3h?Math.sign(previous.flowM3h)*run.config.snapshotS/240/transit:0)
    }
    return turns
  },[run,index,scale])
  useFrame(()=>{
    const {positions,transit,origin}=path
    const time=clock.current
    const duration=transit[128]
    if(!Number.isFinite(duration)||!frame.flowM3h) return
    const turn=phases[frame.elapsedS/c.snapshotS]+Math.sign(frame.flowM3h)*(time-frame.elapsedS/240)/duration
    const pos=cloud.geometry.attributes.position
    const fade=cloud.geometry.attributes.fade
    for(let i=0;i<count;i++){
      const k=i*4
      const age=(cloud.samples[k+3]+time/c.lifetimeS)%1
      const progress=(cloud.samples[k]+turn%1+1)%1*duration
      let a=0,b=128
      while(b-a>1){
        const m=(a+b)>>1
        if(transit[m]<progress) a=m
        else b=m
      }
      const x=positions[a]+(positions[b]-positions[a])*(progress-transit[a])/(transit[b]-transit[a])
      const {r,level}=sample(run,frame,origin+x*scale)
      const [y,z]=particlePoint(r,level,.035+.93*cloud.samples[k+1],.035+.93*cloud.samples[k+2])
      pos.setXYZ(i,x,y/scale,z/scale)
      fade.setX(i,Math.min(1,age*8,(1-age)*8,(.319-Math.abs(x))*70)*(field==='flow'?.84:.24))
    }

    pos.needsUpdate=true
    fade.needsUpdate=true
  })
  if(!Number.isFinite(frame.flowM3h)||!frame.flowM3h||frame.values.areaM2.some(a=>!(a>0))) return null
  return <points geometry={cloud.geometry} frustumCulled={false} renderOrder={3}>
    <shaderMaterial transparent depthWrite={false}
      vertexShader={`attribute float fade; varying float alpha;
      void main(){alpha=fade;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      gl_PointSize=clamp(2.5/gl_Position.w,1.4,4.);}`}
      fragmentShader={`varying float alpha;
      void main(){float d=length(gl_PointCoord-.5);gl_FragColor=vec4(.22,.90,1.,alpha*(1.-smoothstep(.15,.5,d)));}`}/>
  </points>
}
