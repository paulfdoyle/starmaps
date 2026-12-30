import * as THREE from 'three';
export async function nearbyGaia(){
  const [manifestResponse,response]=await Promise.all([fetch('/nearby-gaia-manifest.json'),fetch('/nearby-gaia.json')]);
  if(!manifestResponse.ok||!response.ok)throw Error('The local nearby Gaia snapshot is unavailable');
  const manifest=await manifestResponse.json(),bytes=await response.arrayBuffer();
  if(bytes.byteLength>20000000)throw Error('Nearby Gaia snapshot exceeds the size limit');
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
  if(hash!==manifest.sha256)throw Error('Nearby Gaia checksum mismatch');
  const data=JSON.parse(new TextDecoder().decode(bytes));
  if(data.format!=='starmaps.nearby-gaia.v1'||data.frame!=='ICRS'||data.radius_pc!==50||!data.stars.length||data.stars.length>50000)throw Error('Invalid nearby Gaia snapshot');
  const p=new Float32Array(data.stars.length*3),c=new Float32Array(data.stars.length*3),ids=new Set();
  const linear=v=>{const s=v/255;return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;};
  data.stars.forEach((s,i)=>{const d=Math.hypot(...s.position_pc);if(!/^\d+$/.test(s.source_id)||ids.has(s.source_id)||!Number.isFinite(d)||d<=0||d>50||Math.abs(d-s.distance_pc)>1e-8)throw Error('Invalid nearby Gaia position/membership');ids.add(s.source_id);p.set([s.position_pc[0]/1e6,s.position_pc[2]/1e6,-s.position_pc[1]/1e6],i*3);c.set(s.rgb.map(linear),i*3);});
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.BufferAttribute(p,3));geometry.setAttribute('color',new THREE.BufferAttribute(c,3));
  geometry.setAttribute('sourceIndex',new THREE.BufferAttribute(Float32Array.from(data.stars,(_,i)=>i),1));
  const material=new THREE.ShaderMaterial({vertexColors:true,transparent:true,opacity:0,depthWrite:false,depthTest:false,toneMapped:false,
    uniforms:{pointSize:{value:1.8},fade:{value:0},hiddenIndex:{value:-1},surfaceFade:{value:0}},
    vertexShader:`attribute float sourceIndex;uniform float pointSize,hiddenIndex,surfaceFade;varying vec3 vColour;varying float hidden;void main(){vColour=color;hidden=abs(sourceIndex-hiddenIndex)<.5?surfaceFade:0.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);gl_PointSize=pointSize;}`,
    fragmentShader:`uniform float fade;varying vec3 vColour;varying float hidden;void main(){if(hidden>=1.)discard;float r=length(gl_PointCoord-.5)*2.;if(r>1.)discard;gl_FragColor=vec4(vColour,fade*(1.-hidden)*(1.-smoothstep(.45,1.,r)));\n#include <colorspace_fragment>\n}`});
  material.size=1.8;
  const model=new THREE.Points(geometry,material);model.visible=false;model.onBeforeRender=()=>{material.uniforms.fade.value=material.opacity;material.uniforms.pointSize.value=material.size*rendererPixelRatio();};
  function rendererPixelRatio(){return Math.min(window.devicePixelRatio||1,2);}

  return {model,data};
}
