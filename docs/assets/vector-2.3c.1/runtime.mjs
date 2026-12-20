// WinterGuard 2.3C.1 / S4. Reusable planar renderer, never a wire schema.
// For the planar Branch A cut only. Give each connected, one-sign, known-open
// interval its own seeds. Bounds are generated with the CURRENT phase mesh.
const u=[0,.22,.47,.65,.72,.721,.84,1]
const w=[.00035,.0009,.0015,.00195,.0021,.0061,.0036,.00014]
export function ribbons(T,capacity=24,{lengthScale=1,opacity=1,hz=24}={}) {
  if(!(Number.isFinite(lengthScale)&&lengthScale>0&&lengthScale<=2 &&
       Number.isFinite(opacity)&&opacity>=0&&opacity<=1 &&
       Number.isFinite(hz)&&hz>0&&hz<=120)) throw RangeError('invalid display settings')
  if (!Number.isInteger(capacity) || capacity<1 || capacity>80) throw Error('budget')
  const position=new T.BufferAttribute(new Float32Array(capacity*48),3).setUsage(T.DynamicDrawUsage)
  const color=new T.BufferAttribute(new Float32Array(capacity*48),3)
  const index=new Uint16Array(capacity*42)
  const ramp=['#299c91','#37c5b6','#63ead6','#8cfce2','#baffdd','#ceffe4','#ceffe4','#effff5']
  for(let i=0;i<capacity;i++) {
    for(let k=0;k<8;k++) {
      const a=i*16+k*2
      const c=new T.Color(ramp[k])
      for(const v of [a,a+1]) color.setXYZ(v,c.r,c.g,c.b)
      if(k<7) index.set([a,a+2,a+3,a,a+3,a+1],i*42+6*k)
    }
  }
  const geo=new T.BufferGeometry()
  geo.setAttribute('position',position)
  geo.setAttribute('color',color)
  geo.setIndex(new T.BufferAttribute(index,1))
  geo.setDrawRange(0,0)
  const material=new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide,depthTest:true,toneMapped:false,
    opacity,transparent:opacity<1,depthWrite:opacity===1})
  material.forceSinglePass=true
  const mesh=new T.Mesh(geo,material)
  mesh.frustumCulled=false
  mesh.raycast=()=>{}
  const low=new Float64Array(8), high=new Float64Array(8), x=new Float64Array(8)
  // Intersect slab bounds over BOTH ends of every quad including the tip.
  let last=-Infinity
  // Pure presentation gate. A snapshot, direction, quality or geometry change MUST force it.
  function due(nowMs,force=false) {
    if (!Number.isFinite(nowMs)) return false
    if (!force && nowMs>=last && nowMs-last<1000/hz) return false
    last=nowMs
    return true
  }
  function update(marks,origin,dx,floor,ceiling,signedQ) {
    geo.setDrawRange(0,0)
    if(!marks||!floor?.length||!ceiling?.length||!opacity) return 0
    if(!Number.isFinite(signedQ)||signedQ===0||!Number.isFinite(dx)||dx<=0||!Number.isFinite(origin)) return 0
    let count=0
    outer: for(const {center,lane,v} of marks) {
      if(count>=capacity) break
      if(!Number.isFinite(center)||!Number.isFinite(lane)||lane<0||lane>1) continue
      if(!Number.isFinite(v)||v*signedQ<=0) continue
      const length=lengthScale*Math.sign(v)*Math.min(.082,.014+.026*Math.abs(v))
      low.fill(-Infinity)
      high.fill(Infinity)
      for(let i=0;i<8;i++) {
        x[i]=center+(u[i]-.5)*length
        if(!i) continue
        const a=Math.floor((Math.min(x[i],x[i-1])-origin-.00001)/dx)
        const b=Math.floor((Math.max(x[i],x[i-1])-origin+.00001)/dx)
        if(a<0||b>=floor.length||b>=ceiling.length) continue outer
        for(let j=a;j<=b;j++) {
          if(!Number.isFinite(floor[j])||!Number.isFinite(ceiling[j])) continue outer
          low[i]=Math.max(low[i],floor[j])
          low[i-1]=Math.max(low[i-1],floor[j])
          high[i]=Math.min(high[i],ceiling[j])
          high[i-1]=Math.min(high[i-1],ceiling[j])
        }
      }
      for(let i=0;i<8;i++) {
        const gap=high[i]-low[i]
        if(gap<.002) continue outer
        const r=Math.min(w[i],gap*.29)
        const y=low[i]+r+.00025+lane*(gap-2*r-.0005)
        const id=count*16+2*i
        position.setXYZ(id,x[i],y-r,0)
        position.setXYZ(id+1,x[i],y+r,0)
      }
      count++
    }
    geo.setDrawRange(0,count*42)
    position.needsUpdate=true
    return count
  }
  return {mesh,due,update,dispose(){geo.dispose();material.dispose()}}
}
// Non-quantitative styling should be a separate overlay, never a measurement.
export function field(value,lo,hi,colors) {
  if(![value,lo,hi].every(Number.isFinite)||!(hi>lo)||colors.length<2) return null
  const u=Math.min(1,Math.max(0,(value-lo)/(hi-lo)))*(colors.length-1)
  const i=Math.min(colors.length-2,Math.floor(u))
  return colors[i].map((c,k)=>c+(colors[i+1][k]-c)*(u-i)) // sRGB, convert to linear before GPU upload
}

// Independent rendering helpers; no fetch, global time source, solver or host callbacks.
// Build once per asset/grid version. Profiles are physical [horizontal, ordinate] metres.
export function stationMap(profile,centres) {
  if (!profile || profile.length<2 || !centres?.length) throw RangeError('empty grid')
  const knots=[0]
  for(let i=0;i<profile.length;i++) {
    const [x,y]=profile[i]
    if(!Number.isFinite(x)||!Number.isFinite(y)) throw RangeError('invalid profile')
    if(i===0) continue
    const [a,b]=profile[i-1]
    if(x<=a) throw RangeError('use authored 3D polyline for vertical or folded routes')
    knots.push(knots[i-1]+Math.hypot(x-a,y-b))
  }
  const length=knots.at(-1)
  if(centres.some((s,i)=>!Number.isFinite(s)||s<0||s>length||(i>0&&s<=centres[i-1]))) {
    throw RangeError('invalid centres')
  }
  function right(a,s) {
    let l=0,h=a.length
    while(l<h) {
      const m=(l+h)>>>1
      if(a[m]<=s) l=m+1
      else h=m
    }
    return l
  }
  function at(s) {
    if(!Number.isFinite(s)||s<0||s>length) return null
    const i=Math.min(knots.length-2,right(knots,s)-1)
    const t=(s-knots[i])/(knots[i+1]-knots[i])
    const [x,y]=profile[i], [X,Y]=profile[i+1]
    const b=Math.min(centres.length-1,right(centres,s))
    const a=Math.max(0,b-1)
    const nearest=(s-centres[a]<=centres[b]-s)?a:b
    return {x:x+(X-x)*t,y:y+(Y-y)*t,reach:i,t,nearest}
  }
  return {knots,length,at}
}

// Y-up. For the shell only a transported frame can bridge a vertical.
// Liquid must use gravityUp, not a roll-stabilised cosmetic normal.
export function localFrame(T,direction,previous=null) {
  const t=direction.clone()
  if(!Number.isFinite(t.lengthSq())||t.lengthSq()<1e-20) return null
  t.normalize()
  const gravityUp=new T.Vector3(0,1,0).addScaledVector(t,-t.y)
  const defined=gravityUp.lengthSq()>1e-10
  if(defined) gravityUp.normalize()
  let up
  if(previous) {
    if(previous.t.dot(t)<-0.999999) return null
    up=previous.up.clone().applyQuaternion(new T.Quaternion().setFromUnitVectors(previous.t,t))
  } else up=defined?gravityUp.clone():new T.Vector3(0,0,1)
  const side=t.clone().cross(up).normalize()
  up=side.clone().cross(t).normalize()
  return {t,up,side,gravityUp:defined?gravityUp:null}
}

// Planar physical routes only. Pass sorted station breaks INCLUDING every knot.
// Each ring uses a shared bisector miter. Angle about +X, opening faces +Z.
export function cutShell(T,points,innerR,outerR,steps=32,kept=234) {
  if(![innerR,outerR,kept].every(Number.isFinite)||!(outerR>innerR&&innerR>0) ||
      !Number.isInteger(steps)||steps<3||!(kept>0&&kept<=360)||points.length<2) throw RangeError('shell')
  const pos=[],indices=[],kind=[],hard=new Map()
  const keep=kept*Math.PI/180
  const start=1.5*Math.PI-keep/2
  const tangent=[]
  for(let i=0;i<points.length;i++) {
    const [x,y]=points[i]
    if(!Number.isFinite(x)||!Number.isFinite(y)) throw RangeError('nonfinite point')
    if(!i) continue
    const [a,b]=points[i-1]
    if(x<=a) throw RangeError('use transported frame')
    const length=Math.hypot(x-a,y-b)
    tangent.push([(x-a)/length,(y-b)/length])
  }
  function quad(a,b,c,d) { indices.push(a,b,d,b,c,d) }
  // Duplicate vertices only along hard seams so end faces do not distort shell normals.
  function cap(key,...ids) {
    quad(...ids.map(id=>{
      const ref=key+':'+id
      if(!hard.has(ref)) {
        hard.set(ref,pos.length/3)
        pos.push(pos[id*3],pos[id*3+1],pos[id*3+2])
        kind.push(2)
      }
      return hard.get(ref)
    }))
  }
  const caps=[]
  const stride=2*(steps+1)
  for(let i=0;i<points.length;i++) {
    const [x,y]=points[i]
    const [u,v]=tangent[Math.max(0,i-1)]
    const [U,V]=tangent[Math.min(i,tangent.length-1)]
    const denom=1+u*U+v*V
    if(denom<1e-6) throw RangeError('degenerate miter')
    const nx=-(v+V)/denom, ny=(u+U)/denom
    for(let j=0;j<=steps;j++) {
      const a=start+keep*j/steps
      for(const r of [outerR,innerR]) {
        const h=r*Math.cos(a)
        kind.push(r===outerR?0:1)
        pos.push(x+nx*h,y+ny*h,r*Math.sin(a))
      }
      const p=i*stride+2*j
      if(i) {
        const q=p-stride
        if((pos[p*3]-pos[q*3])*u+(pos[p*3+1]-pos[q*3+1])*v<=0) {
          throw RangeError('overlapping miters: coarsen shell rings near knot, not numerical cells')
        }
        if(j) {
          quad(q-2,q,p,p-2)
          quad(q-1,p-1,p+1,q+1)
        }
        if(kept<360&&j===0) caps.push([0,q,p,p+1,q+1])
        if(kept<360&&j===steps) caps.push([1,q,q+1,p+1,p])
      }
      if(j&&i===0) caps.push([2,p-2,p-1,p+1,p])
      if(j&&i===points.length-1) caps.push([3,p-2,p,p+1,p-1])
    }
  }
  for(const face of caps) cap(...face)
  const geometry=new T.BufferGeometry()
  geometry.setAttribute('surfaceKind',new T.Uint8BufferAttribute(kind,1))
  geometry.setAttribute('position',new T.Float32BufferAttribute(pos,3))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  if(kept===360) {
    const norm=geometry.attributes.normal
    for(let i=0;i<points.length;i++) for(let j=0;j<2;j++) {
      const a=i*stride+j,b=a+steps*2
      const v=new T.Vector3().fromBufferAttribute(norm,a).add(new T.Vector3().fromBufferAttribute(norm,b)).normalize()
      for(const index of [a,b]) norm.setXYZ(index,v.x,v.y,v.z)
    }
  }
  return geometry
}

// Cross-plane gates only. Heights are referenced to the reduced disk's bottom.
// Return null for unknown/invalid. Never use this to override an authoritative area.
export function section(R,r,h,d) {
  if(![R,r,h,d].every(Number.isFinite)||R<=0||r<0||r>R||h<0||d<0||h+d>2*r) return null
  const circle=Math.PI*r*r
  function below(a) {
    if(a===0) return 0
    if(a===2*r) return circle
    const y=r-a
    return r*r*Math.acos(y/r)-y*Math.sqrt(Math.max(0,r*r-y*y))
  }
  const ice=below(h),wet=below(h+d)
  return {wall:Math.PI*R*R-circle,bottom:ice,liquid:wet-ice,gas:circle-wet,
    floor:h-r,level:h+d-r}
}

// Visual aid for the existing 2.3B mass fields. Surface conflict; no repair.
export function inventoryStatus(R,dx,iceKg,waterKg,rhoIce,rhoWater,openM2,tolM2) {
  if(![R,dx,iceKg,waterKg,rhoIce,rhoWater,openM2,tolM2].every(Number.isFinite)) return 'unknown'
  if(Math.min(R,dx,rhoIce,rhoWater)<=0||Math.min(iceKg,waterKg,openM2,tolM2)<0) return 'conflict'
  const bore=Math.PI*R*R
  const occupied=(iceKg/rhoIce+waterKg/rhoWater)/dx
  if(occupied>bore+tolM2||openM2>bore+tolM2||Math.abs(occupied+openM2-bore)>tolM2) return 'conflict'
  return openM2===0?'closed':'consistent'
}

// Approved zero-integral appearance term. Apply only to a valid chord and verify
// tessellated areas independently. Use 0 strength or shading-only for uncertain cells.
export function relief(x,q,margin,strength=0) {
  if(![x,q,margin,strength].every(Number.isFinite)||Math.abs(q)>1||margin<=0||strength<0||strength>1) return 0
  const ripple=.6*Math.sin(136*x)+.25*Math.sin(286*x+.7)+.15*Math.cos(57*x)
  return strength*Math.min(.009,.23*margin)*ripple*(1-q*q)*(1-5*q*q+1.12*q)
}
