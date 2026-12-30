import * as THREE from 'three';
import {SkyTable,rotate,radians} from './mars-sky-math.js';
const base='/mars-demo/journeys/';
let assets;
export async function checkedAsset(url,hash,max){
 const r=await fetch(url);if(!r.ok)throw Error('Missing local asset: '+url);const b=await r.arrayBuffer();if(b.byteLength>max)throw Error('Asset exceeds bounded budget');
 const actual=[...new Uint8Array(await crypto.subtle.digest('SHA-256',b))].map(x=>x.toString(16).padStart(2,'0')).join('');if(actual!==hash)throw Error('Asset checksum mismatch: '+url);return b;
}
export function loadMarsSky(){return assets??=(async()=>{
 const r=await fetch(base+'sky.json');if(!r.ok)throw Error('Mars sky assets unavailable');const m=await r.json();if(m.format!=='starmaps.mars-sky.v1'||m.table.path!=='sky.bin'||m.stars.path!=='stars.json')throw Error('Invalid sky manifest');
 const [b,s]=await Promise.all([checkedAsset(base+'sky.bin',m.table.sha256,5000000),checkedAsset(base+'stars.json',m.stars.sha256,4000000)]),stars=JSON.parse(new TextDecoder().decode(s));
 if(stars.format!=='starmaps.mars-stars.v1'||stars.stars.length!==m.stars.count||stars.stars.length>10000)throw Error('Invalid stars');
 return {table:new SkyTable(b),stars:stars.stars,manifest:m};
})().catch(e=>{assets=null;throw e;});}
const vector=v=>new THREE.Vector3(v[0],v[2],-v[1]);
const clock=t=>new Date(t*1000).toISOString().slice(0,19);
export class MarsSky{
 constructor(scene,camera,aside,view,{onView=()=>{},enabled=true}={}){
  this.scene=scene;this.camera=camera;this.view=view;this.onView=onView;this.enabled=enabled;this.unix=Date.parse('2021-03-05T05:23:17Z')/1000;this.lon=77.45;this.lat=18.44;this.azimuth=0;this.elevation=65;this.overhead=false;this.running=false;
  this.controls=document.createElement('section');this.controls.className='mars-sky-controls';this.controls.innerHTML=`<h3>Mars sky &amp; time</h3><label><input data-sky="enabled" type="checkbox" ${enabled?'checked':''}> Calculated sky and lighting</label><label>UTC sky clock<input data-sky="utc" type="datetime-local" step="1" min="1997-01-01T00:00:00" max="2030-12-31T23:59:59"></label><div class="md-buttons"><button data-sky="sunrise">Sunrise</button><button data-sky="day">Day</button><button data-sky="sunset">Sunset</button><button data-sky="night">Night</button></div><div class="md-buttons"><button data-sky="play">Run sky clock</button><select data-sky="rate" aria-label="Sky time speed"><option value="60">1 minute / sec</option><option value="600" selected>10 minutes / sec</option><option value="3600">1 hour / sec</option></select></div><div class="md-buttons"><button data-sky="overhead">Look overhead</button><button data-sky="earth">Find Earth</button><button data-sky="earthrise">Next Earthrise</button><button data-sky="sun">Find Sun</button><button data-sky="ground">Return to terrain</button></div><p data-sky="info" class="mars-sky-info">Loading offline ephemeris…</p><small>Independent sky clock, not the recorded drive time. JPL DE440s + IAU Mars rotation; 8,404 catalogued stars. Earth marker is an annotation, including in daylight. Geometric horizon; atmosphere and ground illumination are illustrative.</small>`;
  aside.append(this.controls);this.$=s=>this.controls.querySelector(`[data-sky="${s}"]`);this.$('utc').value=clock(this.unix);
  this.$('enabled').onchange=()=>{this.enabled=this.$('enabled').checked;if(!this.enabled)this.setView(false);};
  this.$('utc').onchange=()=>{const t=Date.parse(this.$('utc').value+'Z')/1000;if(Number.isFinite(t)&&this.data&&t>=this.data.table.start&&t<=this.data.table.stop){this.unix=t;this.running=false;this.$('utc').setCustomValidity('');}else this.$('utc').setCustomValidity('Choose a UTC within 1997–2030');this.dirty=true;};
  for(const kind of ['sunrise','sunset','day','night'])this.$(kind).onclick=()=>this.preset(kind);
  this.$('play').onclick=()=>{this.running=!this.running;this.enable();};this.$('overhead').onclick=()=>{this.elevation=75;this.setView(true);};this.$('ground').onclick=()=>this.setView(false);
  this.$('earthrise').onclick=()=>{if(!this.data)return;const t=this.data.table.event(this.unix,this.lon,this.lat,'sunrise','earth');if(t!==null){this.unix=Math.min(this.data.table.stop,t+900);this.$('utc').value=clock(this.unix);this.running=false;this.dirty=true;this.$('earth').click();}};
  for(const name of ['earth','sun'])this.$(name).onclick=()=>{this.enable();this.refresh();if(!this.sample)return;const p=this.sample[name];this.azimuth=p.azimuth*radians;this.elevation=p.altitude;this.setView(true);};
  this.labels={};for(const name of ['Earth','Sun','N','E','S','W']){const el=document.createElement('div');el.className='mars-sky-label';el.textContent=name;el.hidden=true;view.append(el);this.labels[name]=el;}
  this.group=new THREE.Group();scene.add(this.group);this.ready=this.init().catch(e=>{this.$('info').textContent=String(e);this.error=String(e);});
 }
 enable(){this.enabled=true;this.$('enabled').checked=true;}
 setView(value){const changed=this.overhead!==value;this.overhead=value;if(value)this.enable();if(changed)this.onView(value);}
 setLocation(lon,lat){if(this.lon!==lon||this.lat!==lat)this.dirty=true;this.lon=lon;this.lat=lat;}
 setTime(utc){this.unix=Math.max(this.data?.table.start??852076800,Math.min(this.data?.table.stop??1924992000,Date.parse(utc)/1000));this.$('utc').value=clock(this.unix);this.dirty=true;}
 async init(){
  this.data=await loadMarsSky();const r=this.camera.far*.82;this.radius=r;
  const bg=new THREE.ShaderMaterial({side:THREE.BackSide,depthWrite:false,uniforms:{sun:{value:new THREE.Vector3(0,1,0)},day:{value:1}},vertexShader:'varying vec3 dir;void main(){dir=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:`varying vec3 dir;uniform vec3 sun;uniform float day;void main(){vec3 d=normalize(dir);float h=pow(max(0.,1.-max(0.,d.y)),3.);vec3 night=mix(vec3(.0003,.0006,.0012),vec3(.003,.004,.006),h);vec3 daytime=mix(vec3(.28,.155,.095),vec3(.61,.38,.23),h);float halo=pow(max(0.,dot(d,sun)),80.);vec3 colour=mix(night,daytime,day)+vec3(.11,.19,.28)*halo*day;gl_FragColor=vec4(colour,1.);\n#include <colorspace_fragment>\n}`});
  this.background=new THREE.Mesh(new THREE.SphereGeometry(r*1.08,32,20),bg);this.background.renderOrder=-100;this.group.add(this.background);
  const positions=[],colors=[],sizes=[];for(const s of this.data.stars){if(s.direction.length!==3||s.direction.some(x=>!Number.isFinite(x))||!Number.isFinite(s.magnitude))throw Error('Invalid star direction');positions.push(...s.direction.map(x=>x*r));colors.push(...s.rgb.map(x=>new THREE.Color().setRGB(x/255,x/255,x/255,THREE.SRGBColorSpace).r));sizes.push(Math.max(.9,3.8-.48*s.magnitude));}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));g.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));g.setAttribute('size',new THREE.Float32BufferAttribute(sizes,1));
  this.starMaterial=new THREE.ShaderMaterial({depthWrite:false,transparent:true,uniforms:{visibility:{value:0},pixelRatio:{value:Math.min(devicePixelRatio,2)}},vertexShader:'attribute vec3 color;attribute float size;varying vec3 rgb;uniform float pixelRatio;void main(){rgb=color;gl_PointSize=size*pixelRatio;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'varying vec3 rgb;uniform float visibility;void main(){float a=1.-smoothstep(.2,.5,length(gl_PointCoord-.5));gl_FragColor=vec4(rgb,visibility*a);\n#include <colorspace_fragment>\n}'});
  this.stars=new THREE.Points(g,this.starMaterial);this.stars.frustumCulled=false;this.stars.matrixAutoUpdate=false;this.group.add(this.stars);
  this.sunMesh=new THREE.Mesh(new THREE.SphereGeometry(1,24,16),new THREE.MeshBasicMaterial({color:0xfff0d7,depthWrite:false}));this.group.add(this.sunMesh);
  this.earthMesh=new THREE.Points(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3()]),new THREE.PointsMaterial({color:0xb6d9ff,size:4*Math.min(devicePixelRatio,2),sizeAttenuation:false,depthWrite:false}));this.group.add(this.earthMesh);
  const ring=[];for(let i=0;i<=180;i++){const a=i/180*Math.PI*2;ring.push(new THREE.Vector3(Math.sin(a)*r,0,-Math.cos(a)*r));}this.horizon=new THREE.Line(new THREE.BufferGeometry().setFromPoints(ring),new THREE.LineBasicMaterial({color:0x778c9c,transparent:true,opacity:.35,depthWrite:false}));this.group.add(this.horizon);this.dirty=true;
 }
 preset(kind){if(!this.data)return;this.enable();const time=this.data.table.event(this.unix,this.lon,this.lat,kind);if(time===null){this.$('info').textContent='No '+kind+' within the next Martian sol at this location.';return;}this.unix=time;this.$('utc').value=clock(time);this.running=false;this.dirty=true;this.refresh();if(kind==='sunrise'||kind==='sunset'){this.azimuth=this.sample.sun.azimuth*radians;this.elevation=10;this.setView(true);}else if(kind==='night'){this.elevation=65;this.setView(true);}}
 refresh(){if(!this.data)return;this.sample=this.data.table.sample(this.unix,this.lon,this.lat);this.dirty=false;}
 aim(eye){this.camera.position.copy(eye);const az=this.azimuth,el=this.elevation*radians;this.camera.lookAt(eye.clone().add(new THREE.Vector3(Math.sin(az)*Math.cos(el),Math.sin(el),-Math.cos(az)*Math.cos(el))));}
 tick(dt){
  if(this.running&&this.data){this.unix=Math.min(this.data.table.stop,this.unix+dt*Number(this.$('rate').value));if(this.unix===this.data.table.stop)this.running=false;this.dirty=true;}
  if(this.dirty||!this.sample)this.refresh();this.group.visible=this.enabled&&!!this.sample;
  for(const label of Object.values(this.labels))label.hidden=true;
  if(!this.sample||!this.enabled)return null;
  const s=this.sample,r=this.radius;this.group.position.copy(this.camera.position);this.group.updateMatrixWorld(true);
  const day=THREE.MathUtils.smoothstep(s.sun.altitude,-10,5);this.background.material.uniforms.day.value=day;this.background.material.uniforms.sun.value.copy(vector(s.sun.enu));this.starMaterial.uniforms.visibility.value=1-THREE.MathUtils.smoothstep(s.sun.altitude,-13,-3);
  const cols=[[1,0,0],[0,1,0],[0,0,1]].map(v=>{const b=rotate(s.q,v);return s.basis.map(row=>row.reduce((sum,x,i)=>sum+x*b[i],0));}),rows=[cols.map(v=>v[0]),cols.map(v=>v[2]),cols.map(v=>-v[1])];this.stars.matrix.set(...rows[0],0,...rows[1],0,...rows[2],0,0,0,0,1);this.stars.matrixWorldNeedsUpdate=true;
  this.sunMesh.position.copy(vector(s.sun.enu)).multiplyScalar(r);this.sunMesh.scale.setScalar(r*695700/s.sun.distance_km);this.earthMesh.position.copy(vector(s.earth.enu)).multiplyScalar(r);this.earthMesh.visible=s.earth.altitude>0;
  this.horizon.visible=this.overhead;this.camera.updateMatrixWorld();
  const box=this.view.getBoundingClientRect(),label=(name,dir,above)=>{if(!above)return;const v=vector(dir),forward=new THREE.Vector3();this.camera.getWorldDirection(forward);if(v.dot(forward)<=0)return;const p=this.camera.position.clone().addScaledVector(v,r).project(this.camera);if(Math.abs(p.x)>1||Math.abs(p.y)>1)return;const el=this.labels[name];el.hidden=false;el.style.left=((p.x+1)*box.width/2)+'px';el.style.top=((1-p.y)*box.height/2)+'px';};
  label('Earth',s.earth.enu,s.earth.altitude>0);label('Sun',s.sun.enu,s.sun.altitude>-.3);if(this.overhead)for(const [name,v]of Object.entries({N:[0,1,.02],E:[1,0,.02],S:[0,-1,.02],W:[-1,0,.02]}))label(name,v,true);
  this.$('info').textContent=`Earth: altitude ${s.earth.altitude.toFixed(1)}° · azimuth ${s.earth.azimuth.toFixed(1)}°${s.earth.altitude<0?' · below horizon':''}\nSun: altitude ${s.sun.altitude.toFixed(1)}° · azimuth ${s.sun.azimuth.toFixed(1)}°\n${this.lon.toFixed(4)}° E, ${this.lat.toFixed(4)}° N · north = 0°, east = 90°`;
  this.$('play').textContent=this.running?'Pause sky clock':'Run sky clock';if(document.activeElement!==this.$('utc'))this.$('utc').value=clock(this.unix);
  return {sunDirection:vector(s.sun.enu),day,ambient:.025+day*.65,sunIntensity:Math.max(0,Math.sin(s.sun.altitude*radians))*2,groundBrightness:.018+day*.982};
 }
 audit(){return {ready:!!this.data,error:this.error,enabled:this.enabled,overhead:this.overhead,utc:clock(this.unix)+'Z',unix:this.unix,location:[this.lon,this.lat],sun:this.sample?.sun,earth:this.sample?.earth,stars:this.data?.stars.length,running:this.running};}
}
