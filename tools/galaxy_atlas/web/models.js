import * as THREE from 'three';
async function checkedAsset(asset) {
  if(!/^models\/[\w.-]+\.(?:png|gmesh)$/.test(asset.path) && !/^images\/[\w.-]+\.jpg$/.test(asset.path)) throw Error('Unsafe galaxy model asset');
  const response=await fetch('/'+asset.path);if(!response.ok)throw Error('Missing galaxy model asset');
  const bytes=await response.arrayBuffer();if(bytes.byteLength>4*1024*1024)throw Error('Galaxy asset too large');
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
  if(hash!==asset.sha256)throw Error('Galaxy model checksum mismatch');return bytes;
}
async function gridAsset(asset) {
  const compressed=await checkedAsset(asset);
  const reader=new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  const parts=[];let total=0;
  for(;;){const {value,done}=await reader.read();if(done)break;total+=value.length;if(total>20+129*129*8){await reader.cancel();throw Error('Model grid decompression cap');}parts.push(value);}
  const bytes=new Uint8Array(total);let offset=0;for(const part of parts){bytes.set(part,offset);offset+=part.length;}
  const data=new DataView(bytes.buffer);if(total<20||String.fromCharCode(...bytes.slice(0,8))!=='GMSH2\0\0\0')throw Error('Invalid model header');
  const segments=data.getUint32(8,true),count=data.getUint32(12,true),bound=data.getFloat32(16,true);
  if(segments<4||segments>128||count!==(segments+1)**2||total!==20+count*8||!Number.isFinite(bound)||bound<=0||bound>=128)throw Error('Invalid model grid');
  const values=new Float32Array(count*4);for(let i=0;i<values.length;i++)values[i]=data.getInt16(20+i*2,true)/32767*bound;
  return {segments,count,values};
}
async function bitmap(asset) {
  const bytes=await checkedAsset(asset);return createImageBitmap(new Blob([bytes]));
}

export function galaxyFrame(g) {
  const a=g.ra_deg*Math.PI/180,d=g.dec_deg*Math.PI/180;
  const line=new THREE.Vector3(Math.cos(d)*Math.cos(a),Math.cos(d)*Math.sin(a),Math.sin(d));
  const east=new THREE.Vector3(-Math.sin(a),Math.cos(a),0),north=new THREE.Vector3(-Math.sin(d)*Math.cos(a),-Math.sin(d)*Math.sin(a),Math.cos(d));
  const pa=(g.details?.orientation?.position_angle_deg??0)*Math.PI/180,inc=Math.max(0,Math.min(80,g.details?.orientation?.inclination_deg??45))*Math.PI/180;
  const major=north.clone().multiplyScalar(Math.cos(pa)).addScaledVector(east,Math.sin(pa));
  const minor=east.clone().multiplyScalar(Math.cos(pa)).addScaledVector(north,-Math.sin(pa)).multiplyScalar(Math.cos(inc)).addScaledVector(line,Math.sin(inc));
  return {line,east,north,major,minor,normal:major.clone().cross(minor),pa,inc};
}
const mapped=v=>new THREE.Vector3(v.x,v.z,-v.y);
export function modelPose(g) {
  const f=galaxyFrame(g);
  if(['Irregular','Elliptical','Unknown'].includes(g.morphology))return {forward:mapped(f.line.clone().addScaledVector(f.east,.4).addScaledVector(f.north,.2).normalize()),up:mapped(f.north)};
  const angle=50*Math.PI/180;
  return {forward:mapped(f.normal.clone().multiplyScalar(-Math.cos(angle)).addScaledVector(f.minor,Math.sin(angle))),up:mapped(f.minor.clone().multiplyScalar(Math.cos(angle)).addScaledVector(f.normal,Math.sin(angle)))};
}
function cloud(g,grid,pixels,width,height,count) {
  let seed=(Math.imul(g.pgc,2654435761)|1)>>>0;
  const random=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return ((seed>>>0)+.5)/4294967296;};
  const gaussian=()=>Math.sqrt(-2*Math.log(random()))*Math.cos(2*Math.PI*random());
  const cumulative=new Float64Array(width*height);let total=0;
  for(let i=0;i<cumulative.length;i++){const j=i*4,lum=(.2126*pixels[j]+.7152*pixels[j+1]+.0722*pixels[j+2])/255;total+=pixels[j+3]/255*lum**.65;cumulative[i]=total;}
  if(total<=0)throw Error('Empty galaxy light distribution');
  const f=galaxyFrame(g),elliptical=g.morphology==='Elliptical',irregular=g.morphology==='Irregular';
  const t=g.details?.classification?.hecate_t??4,bulgeRadius=elliptical?.32:g.morphology==='Lenticular'?.22:Math.max(.07,Math.min(.22,.23-t*.019));
  const positions=new Float32Array(count*3),colors=new Float32Array(count*4),components=new Uint8Array(count);
  const linear=value=>{const s=value/255;return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;};
  const base=new THREE.Vector3(),v=new THREE.Vector3();let used=0,attempts=0;
  while(used<count&&attempts++<count*50){
    const pick=random()*total;let lo=0,hi=cumulative.length-1;while(lo<hi){const mid=(lo+hi)>>>1;if(cumulative[mid]<pick)lo=mid+1;else hi=mid;}
    const pixel=lo,u=(pixel%width+random())/width,w=(Math.floor(pixel/width)+random())/height;
    const gx=u*grid.segments,gy=w*grid.segments,ix=Math.min(grid.segments-1,Math.floor(gx)),iy=Math.min(grid.segments-1,Math.floor(gy)),fx=gx-ix,fy=gy-iy,side=grid.segments+1,a=iy*side+ix;
    base.set(0,0,0);for(const [index,weight]of[[a,(1-fx)*(1-fy)],[a+1,fx*(1-fy)],[a+side,(1-fx)*fy],[a+side+1,fx*fy]]){base.x+=grid.values[index*4]*weight;base.y+=grid.values[index*4+1]*weight;base.z+=grid.values[index*4+2]*weight;}
    const e=base.dot(f.east),n=base.dot(f.north),skyRadius=Math.hypot(e,n),x=e*Math.sin(f.pa)+n*Math.cos(f.pa),y=(e*Math.cos(f.pa)-n*Math.sin(f.pa))/Math.max(.17365,Math.cos(f.inc));
    const bulge=!irregular&&(elliptical||random()<.94*Math.exp(-.5*(skyRadius/bulgeRadius)**2));let component=0;
    if(bulge){const depth=Math.max(-3,Math.min(3,gaussian()))*bulgeRadius/Math.sqrt(1+(skyRadius/(bulgeRadius*2))**2);v.copy(f.east).multiplyScalar(e).addScaledVector(f.north,n).addScaledVector(f.line,depth);component=1;}
    else if(irregular){const depth=Math.max(-3,Math.min(3,gaussian()))*(.13+.07*Math.exp(-(skyRadius**2)));v.copy(f.east).multiplyScalar(e).addScaledVector(f.north,n).addScaledVector(f.line,depth);component=2;}
    else{const r=Math.hypot(x,y);if(r>1.25||(r>1&&random()>Math.exp(-(((r-1)/.15)**2))))continue;const thick=random()<.12?.085:.026+.012*Math.exp(-r*r/.25),z=Math.max(-3,Math.min(3,gaussian()))*thick;v.copy(f.major).multiplyScalar(x).addScaledVector(f.minor,y).addScaledVector(f.normal,z);}
    positions.set([v.x,v.z,-v.y],used*3);const j=pixel*4;colors.set([linear(pixels[j]),linear(pixels[j+1]),linear(pixels[j+2]),(.64+.25*random())*.90],used*4);components[used]=component;used++;
  }
  if(used!==count)throw Error('Insufficient volume samples');
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.BufferAttribute(positions,3));geometry.setAttribute('color',new THREE.BufferAttribute(colors,4));geometry.computeBoundingSphere();
  const material=new THREE.PointsMaterial({vertexColors:true,size:1.15,sizeAttenuation:false,transparent:true,opacity:1,depthWrite:false,toneMapped:false});
  const points=new THREE.Points(geometry,material);points.userData={pgc:g.pgc,detail:count>1536,points:count,disc_points:components.filter(c=>c===0).length,bulge_points:components.filter(c=>c===1).length,components,source:g.details.image_model.source_observation_id,source_sha256:g.details.image_model.source_image_sha256,primitive:'points',volume:true};
  return points;
}
export function makeModel(g) {
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute([],3));
  return new THREE.Points(geometry,new THREE.PointsMaterial({size:1,sizeAttenuation:false}));
}
export async function imageModel(g,detail=false) {
  const spec=g.details?.image_model;if(!spec)return null;
  const [grid,rgb,mask]=await Promise.all([gridAsset(detail?spec.detail:spec.preview),bitmap({path:spec.texture.rgb_path,sha256:spec.texture.rgb_sha256}),bitmap(spec.texture)]);
  const canvas=document.createElement('canvas');canvas.width=detail?spec.texture.width:128;canvas.height=detail?spec.texture.height:128;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(rgb,0,0,canvas.width,canvas.height);const pixels=ctx.getImageData(0,0,canvas.width,canvas.height);
  ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(mask,0,0,canvas.width,canvas.height);const alpha=ctx.getImageData(0,0,canvas.width,canvas.height);
  for(let i=0;i<pixels.data.length;i+=4)pixels.data[i+3]=alpha.data[i];rgb.close();mask.close();
  return cloud(g,grid,pixels.data,canvas.width,canvas.height,detail?100000:1536);
}
export function disposeImageModel(model){if(model){model.geometry.dispose();model.material.dispose();}}
export function sortModelFaces(model,camera,count=model?.geometry.attributes.position.count) {
  if(!model?.userData.volume)return;
  model.updateMatrixWorld();const matrix=new THREE.Matrix4().multiplyMatrices(camera.matrixWorldInverse,model.matrixWorld),p=model.geometry.attributes.position,depth=new Float32Array(count),v=new THREE.Vector3();
  for(let i=0;i<count;i++)depth[i]=v.fromBufferAttribute(p,i).applyMatrix4(matrix).z;
  const indices=Uint32Array.from({length:count},(_,i)=>i);indices.sort((a,b)=>depth[a]-depth[b]);model.geometry.setIndex(new THREE.BufferAttribute(indices,1));
}

// Visibility boost for unresolved models only. Catalogue coordinates/D25 stay unchanged.
export const OVERVIEW_POINT_BUDGET=240000, OVERVIEW_DETAIL_LIMIT=4;
export const overviewDiameter=(physical,spacing)=>Math.max(physical,Math.max(3,Math.min(9,spacing*.6)));
export const overviewPointCount=diameter=>diameter<14?96:diameter<32?384:diameter<64?1536:diameter<128?6144:diameter<256?24576:100000;
