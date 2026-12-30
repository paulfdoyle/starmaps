// Physical, opaque irregular surfaces shared with the native viewer.
// The fourth colour byte records photograph coverage, never transparency.
import * as THREE from 'three';
const cache=new Map();
export function decodeSurface(buffer){
  const d=new DataView(buffer),magic=new TextDecoder().decode(new Uint8Array(buffer,0,Math.min(8,buffer.byteLength)));
  if(buffer.byteLength<16||magic!=='SURF01\0\0')throw new Error('Invalid surface header');
  const nv=d.getUint32(8,true),nf=d.getUint32(12,true);
  if(nv<4||nv>50000||nf<4||nf>100000||buffer.byteLength!==16+28*nv+12*nf)throw new Error('Invalid surface size');
  const positions=new Float32Array(buffer,16,nv*3),normals=new Float32Array(buffer,16+12*nv,nv*3),rgba=new Uint8Array(buffer,16+24*nv,nv*4),faces=new Uint32Array(buffer,16+28*nv,nf*3);
  if([...positions,...normals].some(v=>!Number.isFinite(v)||Math.abs(v)>=10000)||faces.some(i=>i>=nv))throw new Error('Invalid surface geometry');
  for(let i=0;i<nv;i++)if(Math.abs(Math.hypot(...normals.subarray(i*3,i*3+3))-1)>.01)throw new Error('Invalid surface normal');
  const rgb=new Float32Array(nv*3);
  for(let i=0;i<nv;i++)for(let j=0;j<3;j++){const c=rgba[i*4+j]/255;rgb[i*3+j]=c<=.04045?c/12.92:((c+.055)/1.055)**2.4;}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(positions,3));g.setAttribute('normal',new THREE.BufferAttribute(normals,3));g.setAttribute('surfaceColor',new THREE.BufferAttribute(rgb,3));g.setIndex(new THREE.BufferAttribute(faces,1));g.computeBoundingSphere();return g;
}
export function loadSurface(model){
  if(!cache.has(model.sha256))cache.set(model.sha256,(async()=>{
    if(!/^solar_models\/[a-z]+\.smesh$/.test(model.path))throw new Error('Invalid surface path');
    const response=await fetch('/solar-models/'+model.path.split('/').at(-1));if(!response.ok)throw new Error('Surface download failed');
    const buffer=await response.arrayBuffer();if(buffer.byteLength>3000000)throw new Error('Surface too large');
    const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buffer))].map(x=>x.toString(16).padStart(2,'0')).join('');
    if(hash!==model.sha256)throw new Error('Surface checksum mismatch');
    const g=decodeSurface(buffer);if(g.attributes.position.count!==model.vertices||g.index.count!==model.triangles*3)throw new Error('Surface count mismatch');return g;
  })());
  return cache.get(model.sha256);
}
export function surfaceMaterial(){return new THREE.ShaderMaterial({transparent:true,depthTest:true,depthWrite:true,toneMapped:false,uniforms:{light:{value:new THREE.Vector3()},fade:{value:0},normalRotation:{value:new THREE.Matrix3()}},
  vertexShader:`uniform mat3 normalRotation;attribute vec3 surfaceColor;varying vec3 vColor;varying vec3 vNormal;void main(){vColor=surfaceColor;vNormal=mat3(viewMatrix)*normalRotation*normal;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
  fragmentShader:`varying vec3 vColor;varying vec3 vNormal;uniform vec3 light;uniform float fade;void main(){float d=max(0.,dot(normalize(vNormal),light));gl_FragColor=vec4(vColor*(.22+.78*d),fade);\n#include <colorspace_fragment>\n}`});}
