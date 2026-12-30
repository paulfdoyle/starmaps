// Illustrative whole-Galaxy reference; same fixed seed/parameters as the native model.
// This is independent of observed Gaia stars. Dimensions and sources are documented.
import * as THREE from 'three';
const rotation=[[-.054875657712591654,-.8734370519556157,-.48383507361671546],[.49410943719272676,-.44482972122329517,.7469821839866674],[-.8676661375596576,-.19807633727300053,.4559838136873017]];
export const MW_DIAMETER_KPC=30,MW_RADIUS_MPC=.015;
export const galacticToIcrs=v=>[0,1,2].map(i=>rotation.reduce((sum,row,j)=>sum+row[i]*v[j],0));
export const MW_CENTRE_ICRS=galacticToIcrs([.0082,0,0]);
export const MW_CENTRE=new THREE.Vector3(MW_CENTRE_ICRS[0],MW_CENTRE_ICRS[2],-MW_CENTRE_ICRS[1]);
export function milkyWayModel(){
  let seed=0x4d574159;
  const random=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return ((seed>>>0)+.5)/4294967296;};
  const normal=()=>THREE.MathUtils.clamp(Math.sqrt(-2*Math.log(random()))*Math.cos(Math.PI*2*random()),-3,3);
  const linear=value=>{const s=value/255;return s<=.04045?s/12.92:((s+.055)/1.055)**2.4;};
  const count=100000,positions=new Float32Array(count*3),colors=new Float32Array(count*4),components=new Uint8Array(count);
  const bar=27*Math.PI/180,axis=[-Math.cos(bar),Math.sin(bar)];let used=0;
  while(used<count){
    const choice=random();let x,y,z,component,blue=false;
    if(choice<.16){x=normal()*.10;y=normal()*.075;z=normal()*.05;component=1;}
    else if(choice<.29){const along=normal()*.14,across=normal()*.033;x=axis[0]*along-axis[1]*across;y=axis[1]*along+axis[0]*across;z=normal()*.023;component=1;}
    else{const r=-Math.log(random()*random())*(2.6/15);if(r>1)continue;const arm=random()<.45&&r>.20;
      const angle=arm?Math.log(r)/Math.tan(13*Math.PI/180)+Math.floor(random()*4)*Math.PI/2+normal()*.17:random()*Math.PI*2;
      const thick=random()<.12?.043:.010;x=r*Math.cos(angle);y=r*Math.sin(angle);z=normal()*thick;component=0;blue=arm&&random()<.62;
    }
    if(Math.hypot(x,y)>1)continue;
    const rgb=blue?[174,202,239]:component===1?[247,216,173]:[221,215,202],light=.45+random()*.38,v=galacticToIcrs([x,y,z]);
    positions.set([v[0],v[2],-v[1]],used*3);colors.set([...rgb.map(linear),light*230/255],used*4);components[used]=component;used++;
  }
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.BufferAttribute(positions,3));geometry.setAttribute('color',new THREE.BufferAttribute(colors,4));geometry.computeBoundingSphere();
  const model=new THREE.Points(geometry,new THREE.PointsMaterial({vertexColors:true,size:.8,sizeAttenuation:false,transparent:true,opacity:1,depthWrite:false,toneMapped:false}));
  model.position.copy(MW_CENTRE);model.scale.setScalar(MW_RADIUS_MPC);model.visible=false;
  model.userData={volume:true,illustrative:true,components,points:count,diameterKpc:MW_DIAMETER_KPC,barAngleDeg:27};return model;
}
