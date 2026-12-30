import * as THREE from 'three';
import {loadSurface,surfaceMaterial} from './surfaces.js';
import {placeBodyLabel,contains} from './body-labels.js';
export const AU_MPC=149597870700/3.0856775814913673e22,EARTH_RADIUS_MPC=6378100/3.0856775814913673e22;
export const planetRadius=p=>p?.radius_earth?.value*EARTH_RADIUS_MPC||null;
export const systemRadius=star=>{const values=(star?.planetary_system||[]).filter(p=>p.semi_major_au).map(p=>p.semi_major_au.value*(1+(p.eccentricity?.value||0))*AU_MPC);return values.length?Math.max(...values):null;};
export const systemExtent=star=>{const r=systemRadius(star);return r?Math.max(r,(star.stellar_parameters?.radius_solar?.value||0)*6.957e8/3.0856775814913673e22*4)*1.35:null;};
export const planetExtent=p=>p.surface_model?Math.max(planetRadius(p)*3.2,p.surface_model.max_radius_km*KM_MPC*1.9):planetRadius(p)?planetRadius(p)*3.2:p.semi_major_au.value*AU_MPC*.02;
export const mapped=v=>new THREE.Vector3(v[0],v[2],-v[1]);
export function kepler(mean,e){const m=((mean%(2*Math.PI))+2*Math.PI)%(2*Math.PI);let low=0,high=2*Math.PI;for(let i=0;i<60;i++){const middle=(low+high)/2;if(middle-e*Math.sin(middle)<m)low=middle;else high=middle;}return (low+high)/2;}
export function solarElements(p,days=0){return p.solar_orbit.elements.map((v,i)=>v+p.solar_orbit.rates[i]*(days-(p.solar_orbit.epoch_days||0))/36525);}
export function orbitPoint(star,p,angle,days=0){
  if(p.solar_orbit){
    const [a,e,I,L,peri,node]=solarElements(p,days),inc=I*Math.PI/180,w=(peri-node)*Math.PI/180,n=node*Math.PI/180,x=a*(Math.cos(angle)-e),y=a*Math.sqrt(1-e*e)*Math.sin(angle);
    const X=(Math.cos(w)*Math.cos(n)-Math.sin(w)*Math.sin(n)*Math.cos(inc))*x+(-Math.sin(w)*Math.cos(n)-Math.cos(w)*Math.sin(n)*Math.cos(inc))*y;
    const Y=(Math.cos(w)*Math.sin(n)+Math.sin(w)*Math.cos(n)*Math.cos(inc))*x+(-Math.sin(w)*Math.sin(n)+Math.cos(w)*Math.cos(n)*Math.cos(inc))*y;
    const Z=Math.sin(w)*Math.sin(inc)*x+Math.cos(w)*Math.sin(inc)*y,eps=23.43928*Math.PI/180;
    const centre=interpolateStates(p.orbit_center_states,days)||[0,0,0];return [X,Math.cos(eps)*Y-Math.sin(eps)*Z,Math.sin(eps)*Y+Math.cos(eps)*Z].map((v,i)=>v+centre[i]);
  }
  if(!p.semi_major_au)return null;
  const a=p.semi_major_au.value,e=p.eccentricity?.value||0,ra=star.ra_deg*Math.PI/180,dec=star.dec_deg*Math.PI/180,inc=(p.inclination_deg?.value||0)*Math.PI/180;
  const east=[-Math.sin(ra),Math.cos(ra),0],north=[-Math.sin(dec)*Math.cos(ra),-Math.sin(dec)*Math.sin(ra),Math.cos(dec)],radial=[Math.cos(dec)*Math.cos(ra),Math.cos(dec)*Math.sin(ra),Math.sin(dec)];
  const x=a*(Math.cos(angle)-e),y=a*Math.sqrt(1-e*e)*Math.sin(angle);
  return east.map((v,i)=>v*x+(north[i]*Math.cos(inc)+radial[i]*Math.sin(inc))*y);
}
export function orbitOffset(star,p,index,days){const state=interpolateStates(p.states,days);if(state)return state;if(p.solar_orbit){const [a,e,I,L,peri]=solarElements(p,days);return orbitPoint(star,p,kepler((L-peri)*Math.PI/180,e),days);}const mean=.6+index*2.399963229728653+(p.period_days?2*Math.PI*days/p.period_days.value:0);return orbitPoint(star,p,kepler(mean,p.eccentricity?.value||0));}
export function planetPosition(star,p,index,days){const offset=orbitOffset(star,p,index,days);return offset?mapped(star.position_pc.map((v,i)=>v/1e6+offset[i]*AU_MPC)):null;}
export function systemQuaternion(star){const ra=(star.source_id==='Sun'?270:star.ra_deg)*Math.PI/180,dec=(star.source_id==='Sun'?66.56072:star.dec_deg)*Math.PI/180,e=mapped([-Math.sin(ra),Math.cos(ra),0]),n=mapped([-Math.sin(dec)*Math.cos(ra),-Math.sin(dec)*Math.sin(ra),Math.cos(dec)]),r=mapped([Math.cos(dec)*Math.cos(ra),Math.cos(dec)*Math.sin(ra),Math.sin(dec)]);return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(e,n,r)).multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(.5,.2,0)));}

export function interpolateStates(rows,days){
  if(!rows||rows.length<2||days<rows[0][0]||days>rows.at(-1)[0])return null;
  let low=1,high=rows.length-1;while(low<high){const middle=(low+high)>>1;if(rows[middle][0]<days)low=middle+1;else high=middle;}
  const a=rows[low-1],b=rows[low],dt=b[0]-a[0],t=(days-a[0])/dt,t2=t*t,t3=t2*t;
  return [0,1,2].map(i=>(2*t3-3*t2+1)*a[i+1]+(t3-2*t2+t)*dt*a[i+4]+(-2*t3+3*t2)*b[i+1]+(t3-t2)*dt*b[i+4]);
}
export function moonPosition(star,index,moon,days){const p=star.planetary_system[index],offset=orbitOffset(star,p.moons[moon],moon,days);return planetPosition(star,p,index,days).add(mapped(offset).multiplyScalar(AU_MPC));}
export function moonExtent(p){const a=(p.moons||[]).filter(m=>m.semi_major_au).map(m=>m.semi_major_au.value*(1+(m.eccentricity?.value||0))*AU_MPC*1.35);return a.length?Math.max(...a):null;}
const KM_MPC=1000/3.0856775814913673e22;
const normalize=v=>{const n=Math.hypot(...v)||1;return v.map(x=>x/n);},cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
export function bodyBasis(p,days){
  if(p.surface_model&&p.surface_model.orientation!=='parent_locked')return p.surface_model.basis_icrf;
  if(p.tidal_lock&&p.states?.length){let row=p.states.find(r=>r[0]>=days)||p.states.at(-1),x=normalize(row.slice(1,4).map(v=>-v)),z=normalize(cross(row.slice(1,4),row.slice(4,7)));return [x,normalize(cross(z,x)),z];}
  const [ra,dec]=(p.pole_ra_dec||[0,90]).map(v=>v*Math.PI/180),z=[Math.cos(dec)*Math.cos(ra),Math.cos(dec)*Math.sin(ra),Math.sin(dec)],x=Math.abs(z[2])>.99999?[1,0,0]:normalize(cross([0,0,1],z));return [x,normalize(cross(z,x)),z];
}
// Avoid an approach that puts the parent planet's disc over the selected moon.
export function moonInspectionBasis(model,offset,parentRadiusAu){
  const b=model.basis_icrf,distance=Math.hypot(...offset);if(distance<=parentRadiusAu||parentRadiusAu<=0)return b;
  const d=normalize(offset),alignment=b[2].reduce((s,v,i)=>s+v*d[i],0);
  if(Math.sqrt(Math.max(0,1-alignment*alignment))>parentRadiusAu/distance*1.35)return b;
  const view=b[2].map((v,i)=>v-alignment*d[i]),z=normalize(Math.hypot(...view)>1e-6?view:cross(d,b[0]));
  const right=cross(b[1],z),x=normalize(Math.hypot(...right)>1e-6?right:cross(b[0],z));return [x,normalize(cross(z,x)),z];
}
function sphereGeometry(){const positions=[],uv=[],indices=[],rows=64,cols=128;for(let row=0;row<=rows;row++){const v=row/rows,lat=Math.PI/2-v*Math.PI;for(let col=0;col<=cols;col++){const u=col/cols,lon=u*2*Math.PI;positions.push(Math.cos(lat)*Math.cos(lon),Math.cos(lat)*Math.sin(lon),Math.sin(lat));uv.push(u,v);}}for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){const a=r*(cols+1)+c,b=a+cols+1;indices.push(a,b,a+1,a+1,b,b+1);}const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.setIndex(indices);g.computeVertexNormals();return g;}
export function planetaryScene(scene,labelHost,stellar,onSelect=()=>{}){
  const leaders=document.createElementNS('http://www.w3.org/2000/svg','svg');leaders.classList.add('body-label-leaders');leaders.setAttribute('aria-hidden','true');labelHost.append(leaders);
  const orbitGroup=new THREE.Group();orbitGroup.scale.setScalar(AU_MPC);scene.add(orbitGroup);
  const globe=sphereGeometry(),textureLoader=new THREE.TextureLoader(),textureCache=new Map();let source=null,entries=[],checks=[],moonChecks=[],failures=[];
  const white=new THREE.DataTexture(new Uint8Array([255,255,255,255]),1,1);white.needsUpdate=true;
  function mapFor(p){if(!p.texture)return white;const path='/solar-assets/'+p.texture.path.split('/').at(-1);if(!textureCache.has(path)){const t=textureLoader.load(path,()=>{t.userData.loaded=true;},undefined,()=>failures.push(path));t.flipY=false;t.colorSpace=THREE.SRGBColorSpace;t.wrapS=THREE.RepeatWrapping;t.userData.loaded=false;textureCache.set(path,t);}return textureCache.get(path);}
  function clear(){for(const e of entries){e.line.geometry.dispose();e.line.material.dispose();orbitGroup.remove(e.line);scene.remove(e.body);e.disposed=true;e.body.material.dispose();if(e.rings){scene.remove(e.rings);e.rings.geometry.dispose();e.rings.material.dispose();}e.label.remove();e.leader.remove();}entries=[];}
  function make(star,p,index,moon=null){
    const vertices=[];for(let j=0;j<=192;j++)vertices.push(mapped(orbitPoint(star,p,j*2*Math.PI/192)));
    const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints(vertices),new THREE.LineBasicMaterial({color:0x567b91,transparent:true,opacity:.6,depthTest:false,depthWrite:false,toneMapped:false}));line.renderOrder=8;orbitGroup.add(line);
    const map=mapFor(p),material=new THREE.ShaderMaterial({transparent:true,depthTest:true,depthWrite:true,toneMapped:false,uniforms:{light:{value:new THREE.Vector3()},fade:{value:0},map:{value:map},uvRect:{value:new THREE.Vector4(...(p.texture?.uv_rect||[0,0,1,1]))},albedo:{value:new THREE.Color(p.texture?'#ffffff':`rgb(${(p.display_rgb||[185,182,175]).join(',')})`)}},
      vertexShader:`varying vec3 vNormal;varying vec2 vUv;void main(){vUv=uv;vNormal=normalize(normalMatrix*normal);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
      fragmentShader:`varying vec3 vNormal;varying vec2 vUv;uniform vec3 light;uniform float fade;uniform sampler2D map;uniform vec4 uvRect;uniform vec3 albedo;void main(){float d=max(0.,dot(normalize(vNormal),light));gl_FragColor=vec4(texture2D(map,mix(uvRect.xy,uvRect.zw,vUv)).rgb*albedo*(.075+.925*d),fade);\n#include <colorspace_fragment>\n}`});
    const body=new THREE.Mesh(globe,material);body.frustumCulled=false;scene.add(body);
    let rings=null;if(p.name==='Saturn'){
      const pos=[],col=[],idx=[],r=p.radius_earth.value*6378.1,bands=[[74658,91975,.35],[91975,117507,.88],[122340,133410,.65],[133735,136487,.65],[136529,136780,.6],[139800,139850,.4]];
      for(const [a,b,opacity]of bands)for(let strip=0;strip<24;strip++)for(let j=0;j<192;j++){const start=pos.length/3,shade=.9+.1*Math.sin(strip*2.7);for(const [radius,angle]of[[a+(b-a)*strip/24,j],[a+(b-a)*(strip+1)/24,j],[a+(b-a)*(strip+1)/24,j+1],[a+(b-a)*strip/24,j+1]]){const t=angle*2*Math.PI/192;pos.push(radius/r*Math.cos(t),radius/r*Math.sin(t),0);col.push(.81*shade,.75*shade,.62*shade,opacity);}idx.push(start,start+1,start+2,start,start+2,start+3);}
      const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));g.setAttribute('ringColor',new THREE.Float32BufferAttribute(col,4));g.setIndex(idx);
      const mat=new THREE.ShaderMaterial({transparent:true,depthTest:true,depthWrite:false,side:THREE.DoubleSide,toneMapped:false,uniforms:{fade:{value:0},sunLocal:{value:new THREE.Vector3()},axes:{value:new THREE.Vector3(60268/r,60268/r,54364/r)}},vertexShader:`attribute vec4 ringColor;varying vec4 vColor;varying vec3 vLocal;void main(){vColor=ringColor;vLocal=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,fragmentShader:`varying vec4 vColor;varying vec3 vLocal;uniform vec3 sunLocal,axes;uniform float fade;void main(){vec3 p=vLocal/axes,d=sunLocal/axes;float a=dot(d,d),b=2.*dot(p,d),c=dot(p,p)-1.,disc=b*b-4.*a*c;float shadow=(disc>0.&&(-b-sqrt(max(0.,disc)))/(2.*a)>0.)?.18:1.;gl_FragColor=vec4(vColor.rgb*(.45+.55*abs(sunLocal.z))*shadow,vColor.a*fade);\n#include <colorspace_fragment>\n}`});rings=new THREE.Mesh(g,mat);rings.frustumCulled=false;scene.add(rings);
    }
    const label=document.createElement('div');label.className='planet-locator body-locator';
    const ring=document.createElement('span'),text=document.createElement('button');ring.className='planet-ring';text.className='body-nameplate';text.type='button';text.textContent=p.name;text.setAttribute('aria-label','Visit '+p.name);text.dataset.bodyPlanetIndex=index;if(moon!==null)text.dataset.bodyMoonIndex=moon;
    text.onclick=e=>{e.stopPropagation();onSelect({index,moonIndex:moon});};
    const leader=document.createElementNS('http://www.w3.org/2000/svg','line');leaders.append(leader);
    label.append(ring,text);labelHost.append(label);const entry={index,moon,p,line,body,rings,label,ring,map,text,leader,surfaceModel:false};entries.push(entry);
    if(p.surface_model)loadSurface(p.surface_model).then(geometry=>{
      if(entry.disposed)return;body.material.dispose();body.geometry=geometry;body.material=surfaceMaterial();entry.surfaceModel=true;
    }).catch(error=>failures.push(p.name+': '+error.message));
  }
  function build(star,selected){clear();source=star?`${star.source_id}:${selected}`:'none';if(!star)return;for(const [i,p]of(star.planetary_system||[]).entries()){if(!p.semi_major_au)continue;make(star,p,i);if(selected===i)for(const [j,m]of(p.moons||[]).entries())make(star,m,i,j);}}
  return {update(star,camera,span,width,height,days,enabled,selected,selectedMoon=null){
    const key=star?`${star.source_id}:${selected}`:'none';if(key!==source)build(star,selected);orbitGroup.visible=Boolean(enabled&&star);checks=[];moonChecks=[];
    if(!star){for(const e of entries){e.body.visible=false;e.label.hidden=true;e.leader.style.display='none';if(e.rings)e.rings.visible=false;}return checks;}
    orbitGroup.position.copy(mapped(star.position_pc.map(v=>v/1e6)));orbitGroup.updateMatrixWorld();
    const depths=[{depth:mapped(star.position_pc.map(v=>v/1e6)).applyMatrix4(camera.matrixWorldInverse).z,entry:null}];
    for(const entry of entries){const {p,index,moon}=entry,offset=orbitOffset(star,p,moon??index,days),world=moon===null?planetPosition(star,p,index,days):moonPosition(star,index,moon,days),radius=planetRadius(p),pixels=radius?radius/span*height/2:0,t=THREE.MathUtils.clamp((pixels-1.5)/2.5,0,1),fade=t*t*(3-2*t),axes=p.shape_axes_km?.map(v=>v*KM_MPC)||[radius,radius,radius];
      const basis=bodyBasis(p,days),matrix=new THREE.Matrix4().makeBasis(...basis.map(mapped));entry.body.quaternion.setFromRotationMatrix(matrix);entry.body.position.copy(world);if(entry.surfaceModel)entry.body.scale.setScalar(KM_MPC);else entry.body.scale.set(...axes.map(v=>v||1));entry.body.visible=Boolean(enabled&&radius&&fade>0);entry.body.updateMatrixWorld();
      if(entry.surfaceModel)entry.body.material.uniforms.normalRotation.value.setFromMatrix4(matrix);
      const light=mapped(star.position_pc.map(v=>v/1e6)).sub(world).normalize();entry.body.material.uniforms.light.value.copy(light).transformDirection(camera.matrixWorldInverse);entry.body.material.uniforms.fade.value=fade;
      if(entry.rings){entry.rings.visible=entry.body.visible;entry.rings.position.copy(world);entry.rings.quaternion.copy(entry.body.quaternion);entry.rings.scale.setScalar(radius);entry.rings.material.uniforms.fade.value=fade;entry.rings.material.uniforms.sunLocal.value.copy(light).applyQuaternion(entry.body.quaternion.clone().invert());entry.rings.updateMatrixWorld();}
      const vertices=entry.line.geometry.attributes.position,centre=moon===null?new THREE.Vector3():planetPosition(star,star.planetary_system[index],index,days).sub(orbitGroup.position).divideScalar(AU_MPC);for(let j=0;j<=192;j++){const v=mapped(orbitPoint(star,p,j*2*Math.PI/192,days)).add(centre);vertices.setXYZ(j,v.x,v.y,v.z);}vertices.needsUpdate=true;entry.line.geometry.computeBoundingSphere();entry.line.visible=enabled&&(moon!==null||span/(systemRadius(star)||span)>.006);entry.line.material.opacity=Math.min(.6,moon!==null?.5:span/(systemRadius(star)||span)*3);
      const q=world.clone().project(camera),x=(q.x+1)*width/2,y=(1-q.y)*height/2,inView=enabled&&Math.abs(q.x)<=1&&Math.abs(q.y)<=1&&q.z>=-1&&q.z<=1;
      entry.label.hidden=!inView;entry.label.style.left=x+'px';entry.label.style.top=y+'px';
      const chosen=moon===null?selected===index&&selectedMoon===null:selectedMoon===moon;
      const bound=p.surface_model?pixels*p.surface_model.max_radius_km/(p.radius_earth.value*6378.1):pixels;
      const marker=chosen?Math.max(1,bound)+6:5;entry.marker=marker;entry.chosen=chosen;
      entry.ring.style.width=entry.ring.style.height=marker*2+'px';entry.ring.style.left=entry.ring.style.top=-marker+'px';
      entry.text.setAttribute('aria-pressed',String(chosen));
      entry.showName=inView&&!(star.source_id==='Sun'&&moon===null&&!chosen&&world.distanceTo(mapped(star.position_pc.map(v=>v/1e6)))/span*height/2<28);
      const check={index,moonIndex:moon,name:p.name,worldPositionMpc:[world.x,-world.z,world.y],offsetAu:offset,radiusMpc:radius,radiusEarth:p.radius_earth?.value??null,radiusOrigin:p.radius_earth?.origin??null,radiusPixels:pixels,boundingRadiusPixels:bound,irregularModelLoaded:entry.surfaceModel,modelKind:p.surface_model?.kind,modelVertices:entry.surfaceModel?entry.body.geometry.attributes.position.count:0,modelTriangles:entry.surfaceModel?entry.body.geometry.index.count/3:0,modelSource:p.surface_model?.source_page,photoVertexFraction:p.surface_model?.photo_vertex_fraction,x,y,inView,surfaceVisible:entry.body.visible,textured:!!p.texture&&!!entry.map.userData.loaded,textureSource:p.texture?.credit,shapeAxesKm:p.shape_axes_km,ringsVisible:!!entry.rings?.visible};(moon===null?checks:moonChecks).push(check);depths.push({depth:world.clone().applyMatrix4(camera.matrixWorldInverse).z,entry});
    }
    const all=[...checks,...moonChecks],occupied=all.filter(c=>c.inView).map(c=>[c.x-8,c.y-8,16,16]);
    for(const check of all){
      const entry=entries.find(e=>e.index===check.index&&e.moon===check.moonIndex);
      const w=Math.max(52,check.name.length*7+18),h=24;
      const rect=entry.showName?placeBodyLabel(check.x,check.y,entry.marker,w,h,[0,110,width,Math.max(100,height-125)],occupied):null;
      check.labelRect=rect;check.labelVisible=!!rect;entry.text.hidden=!rect;entry.leader.style.display=rect?'':'none';
      if(rect){
        occupied.push(rect);entry.text.style.left=rect[0]-check.x+'px';entry.text.style.top=rect[1]-check.y+'px';entry.text.style.width=rect[2]+'px';entry.text.style.height=rect[3]+'px';
        const endX=Math.max(rect[0],Math.min(rect[0]+rect[2],check.x)),endY=Math.max(rect[1],Math.min(rect[1]+rect[3],check.y));
        for(const [key,value]of Object.entries({x1:check.x,y1:check.y,x2:endX,y2:endY}))entry.leader.setAttribute(key,value);
      }
    }
    depths.sort((a,b)=>a.depth-b.depth).forEach(({entry},i)=>{if(entry){entry.body.renderOrder=20+i*2;if(entry.rings)entry.rings.renderOrder=21+i*2;}else{stellar.surface.renderOrder=20+i*2;stellar.glow.renderOrder=18;}});return checks;
  },moons:()=>moonChecks,failures:()=>failures,pick(event,bounds){
    const x=event.clientX-bounds.left,y=event.clientY-bounds.top,all=[...moonChecks,...checks];
    const label=all.find(c=>c.inView&&contains(c.labelRect,x,y));if(label)return {index:label.index,moonIndex:label.moonIndex};
    let best=12,chosen=null;for(const c of all){if(!c.inView)continue;const d=Math.hypot(x-c.x,y-c.y);if(d<best){best=d;chosen={index:c.index,moonIndex:c.moonIndex};}}return chosen;
  }};
}
