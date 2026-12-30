import * as THREE from 'three';
import {checkedAsset} from './mars-sky.js';

export async function stereoMesh(base,asset){
  if(!['terrain.mesh','terrain.mesh.gz','terrain-render.mesh','terrain-render.mesh.gz'].includes(asset.path))throw Error('Invalid terrain asset');
  let bytes=await checkedAsset(base+asset.path,asset.sha256,150000000);
  if(asset.encoding==='gzip'){
    if(!Number.isInteger(asset.decoded_size)||asset.decoded_size>150000000)throw Error('Invalid decoded terrain size');
    bytes=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    if(bytes.byteLength!==asset.decoded_size)throw Error('Decoded terrain size mismatch');
    const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
    if(hash!==asset.decoded_sha256)throw Error('Decoded terrain checksum mismatch');
  }
  return bytes;
}

// Photographic distant context, never a collider or a substitute depth model.
// The near foreground is clipped to exclude the capture rover. Where visible
// through a terrain gap this remains a fixed photograph, never measured ground.
export class RecordedScenery extends THREE.Mesh{
  constructor(texture){
    super(new THREE.SphereGeometry(600,64,32),new THREE.ShaderMaterial({side:THREE.BackSide,transparent:true,depthWrite:false,uniforms:{photo:{value:texture},opacity:{value:1},exposure:{value:1}},vertexShader:'varying vec3 direction;void main(){direction=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'uniform sampler2D photo;uniform float opacity;uniform float exposure;varying vec3 direction;void main(){vec3 d=normalize(direction);vec2 uv=vec2(fract(atan(d.x,-d.z)/6.283185307+1.),.5-asin(d.y)/3.141592654);vec4 c=texture2D(photo,uv);gl_FragColor=vec4(c.rgb*exposure,c.a*opacity*smoothstep(-.30,-.23,d.y));\n#include <colorspace_fragment>\n}'}));
    this.renderOrder=-10;this.frustumCulled=false;
  }
  update(camera,owner,alpha){
    alpha*=1-(owner.qualityMap?.opacity??0);
    const brightness=owner.ground?.material.color.r??1;
    this.visible=!!(owner.$('photo-context')?.checked&&!owner.sky.overhead&&brightness>.12&&alpha>.001);
    this.position.copy(camera.position);this.material.uniforms.opacity.value=alpha;this.material.uniforms.exposure.value=Math.min(1,brightness);
  }
  dispose(){this.parent?.remove(this);this.geometry.dispose();this.material.dispose();}
}
