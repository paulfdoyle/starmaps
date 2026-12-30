// Full official NASA model: source UVs/material textures and normals, without LOD loss.
import * as THREE from 'three';
export function decodeRover(bytes,meta){
 const d=new DataView(bytes);if(bytes.byteLength<16||new TextDecoder().decode(new Uint8Array(bytes,0,8))!=='MARSMSH1')throw Error('Invalid detailed rover header');
 const nv=d.getUint32(8,true),nf=d.getUint32(12,true);if(nv<4||nv>=300000||nf<4||nf>=250000||bytes.byteLength!==16+nv*48+nf*12||nv!==meta.vertices||nf!==meta.triangles)throw Error('Invalid detailed rover size');
 const packed=new Float32Array(bytes,16,nv*12),indices=new Uint32Array(bytes,16+nv*48,nf*3);if(packed.some(v=>!Number.isFinite(v))||indices.some(v=>v>=nv))throw Error('Invalid detailed rover geometry');
 const position=new Float32Array(nv*3),normal=new Float32Array(nv*3),uv=new Float32Array(nv*2),colour=new Float32Array(nv*3);
 for(let i=0;i<nv;i++){for(let k=0;k<3;k++){position[i*3+k]=packed[i*12+k];normal[i*3+k]=packed[i*12+3+k];colour[i*3+k]=packed[i*12+8+k];}uv[i*2]=packed[i*12+6];uv[i*2+1]=packed[i*12+7];}
 const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.BufferAttribute(position,3));g.setAttribute('normal',new THREE.BufferAttribute(normal,3));g.setAttribute('uv',new THREE.BufferAttribute(uv,2));g.setAttribute('color',new THREE.BufferAttribute(colour,3));g.setIndex(new THREE.BufferAttribute(indices,1));g.computeBoundingBox();g.computeBoundingSphere();return g;
}
