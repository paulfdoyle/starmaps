import * as THREE from 'three';
export const SOLAR_RADIUS_MPC=6.957e8/3.0856775814913673e22;
export const stellarRadius=star=>star?.stellar_parameters?.radius_solar?.value*SOLAR_RADIUS_MPC||null;
export const stellarExtent=star=>stellarRadius(star)?stellarRadius(star)*3.2:.0000009;
const noise=`
float hash(vec3 p){return fract(sin(dot(p,vec3(127.1,311.7,74.7)))*43758.5453);}
float noise(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z);}`;
export function stellarSurface(group){
  const uniforms={colour:{value:new THREE.Color()},seed:{value:0},fade:{value:0}};
  const material=new THREE.ShaderMaterial({uniforms,transparent:true,depthTest:false,depthWrite:false,toneMapped:false,
    vertexShader:`varying vec3 localPosition;varying vec3 viewNormal;void main(){localPosition=position;viewNormal=normalize(normalMatrix*normal);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`uniform vec3 colour;uniform float seed,fade;varying vec3 localPosition;varying vec3 viewNormal;${noise}
    void main(){vec3 p=normalize(localPosition)*38.+seed;float grain=.7*noise(p)+.3*noise(p*2.7);float mu=max(0.,normalize(viewNormal).z);float light=(.4+.6*mu)*(.86+.25*grain);gl_FragColor=vec4(colour*light,fade);#include <colorspace_fragment>}`.replace(';#include',';\n#include')});
  const surface=new THREE.Mesh(new THREE.SphereGeometry(1,128,96),material);surface.renderOrder=12;surface.frustumCulled=false;
  const glowMaterial=new THREE.ShaderMaterial({uniforms,transparent:true,depthTest:false,depthWrite:false,toneMapped:false,
    vertexShader:`varying vec2 vUv;void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`uniform vec3 colour;uniform float fade;varying vec2 vUv;void main(){float r=length(vUv-.5)*2.;float a=pow(max(0.,1.-r),3.)*.28*fade;gl_FragColor=vec4(colour,a);\n#include <colorspace_fragment>\n}`});
  const glow=new THREE.Mesh(new THREE.PlaneGeometry(1,1),glowMaterial);glow.renderOrder=11;glow.frustumCulled=false;
  group.add(glow,surface);
  return {surface,glow,update(star,camera,span,height,enabled){
    const radius=stellarRadius(star),pixels=radius?radius/span*height/2:0;
    const t=THREE.MathUtils.clamp((pixels-1.5)/2.5,0,1),fade=t*t*(3-2*t);
    surface.visible=glow.visible=Boolean(enabled&&radius&&fade>0);
    if(surface.visible){
      const p=star.position_pc;surface.position.set(p[0]/1e6,p[2]/1e6,-p[1]/1e6);surface.scale.setScalar(radius);surface.updateMatrixWorld();
      glow.position.copy(surface.position);glow.scale.setScalar(radius*5.6);glow.quaternion.copy(camera.quaternion);glow.updateMatrixWorld();
      uniforms.colour.value.setRGB(...star.rgb.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;}));uniforms.seed.value=Number(star.source_id.slice(-6))%1000;uniforms.fade.value=fade;
    }
    return {visible:surface.visible,lod:!radius?'unresolved':pixels<1.5?'point':pixels<4?'transition':'photosphere',radiusMpc:radius,radiusSolar:star?.stellar_parameters?.radius_solar?.value??null,radiusPixels:pixels,opacity:fade,physicalScale:true,granulation:'illustrative; fixed to model while orbiting',colourSource:star?.colour_source};
  }};
}
