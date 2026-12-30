// Reversible 5 cm soil-offset field. Same presets and bilinear sampling as Rust.
export const SIDE=1001,STEP=.05,ORIGIN=-25;
const smooth=(a,b,x)=>{const t=Math.min(1,Math.max(0,(x-a)/(b-a)));return t*t*(3-2*t);};
export class Regolith{
 constructor(){this.values=new Float32Array(SIDE*SIDE);this.dirty=false;this.maxDepth=0;}
 clear(){this.values.fill(0);this.maxDepth=0;this.dirty=true;}
 sample(e,n){const x=(e-ORIGIN)/STEP,y=(n-ORIGIN)/STEP;if(!Number.isFinite(x)||!Number.isFinite(y)||x<0||y<0||x>SIDE-1||y>SIDE-1)return 0;const ix=Math.min(SIDE-2,Math.floor(x)),iy=Math.min(SIDE-2,Math.floor(y)),u=x-ix,v=y-iy,at=(a,b)=>this.values[b*SIDE+a];return(at(ix,iy)*(1-u)+at(ix+1,iy)*u)*(1-v)+(at(ix,iy+1)*(1-u)+at(ix+1,iy+1)*u)*v;}
 set(i,value){this.values[i]=value;this.maxDepth=Math.max(this.maxDepth,-this.values[i]);this.dirty=true;}
 rollback(edit){for(let j=edit.length-1;j>=0;j--)this.set(...edit[j]);this.maxDepth=this.values.reduce((a,v)=>Math.max(a,-v),0);}
 compact(base,previous,pose,wheelDelta,soil,slip,seconds){
  const edit=[];if(soil==='firm')return edit;const staticDepth=soil==='sand'?.018:.006,driveDepth=soil==='sand'?.035+.035*slip:.012+.012*slip;
  for(let i=0;i<6;i++){
   const a=(previous||pose).centres[i],b=pose.centres[i],distance=Math.hypot(b[0]-a[0],b[1]-a[1]);if(distance>.6)continue;
   const steps=Math.max(1,Math.ceil(distance/.035)),depth=distance>1e-7||Math.abs(wheelDelta[i])>1e-7?driveDepth:staticDepth,gain=1-Math.exp(-(Math.max(0,seconds)*.9+distance/.09+Math.abs(wheelDelta[i])*slip/.12)/steps);if(gain<1e-9)continue;
   const steer=pose.steering[i],axle=[0,1].map(k=>pose.axes[0][k]*Math.cos(steer)+pose.axes[2][k]*Math.sin(steer)),norm=Math.max(1e-9,Math.hypot(...axle));axle[0]/=norm;axle[1]/=norm;const forward=[-axle[1],axle[0]];
   for(let j=1;j<=steps;j++){
    const t=j/steps,e=a[0]+(b[0]-a[0])*t,n=a[1]+(b[1]-a[1])*t,z=base(e,n);if(z===null||z===undefined)continue;
    const offsets=[[.24,0],[-.24,0],[0,.24],[0,-.24],[.17,.17],[-.17,-.17],[.17,-.17],[-.17,.17]],s=offsets.map(p=>base(e+p[0],n+p[1]));if(s.some(v=>v===null||v===undefined))continue;
    const gradient=[(s[0]-s[1])/.48,(s[2]-s[3])/.48],rough=Math.max(...s.map((h,k)=>Math.abs(h-z-gradient[0]*offsets[k][0]-gradient[1]*offsets[k][1]))),yielding=(1-smooth(.018,.055,rough))*(1-smooth(.7,1,Math.hypot(...gradient)));if(yielding<.01)continue;
    const lo=[e-.39,n-.39].map(v=>Math.max(0,Math.min(SIDE-1,Math.floor((v-ORIGIN)/STEP)))),hi=[e+.39,n+.39].map(v=>Math.max(0,Math.min(SIDE-1,Math.ceil((v-ORIGIN)/STEP))));
    for(let y=lo[1];y<=hi[1];y++)for(let x=lo[0];x<=hi[0];x++){
     const world=[ORIGIN+x*STEP,ORIGIN+y*STEP],q=[world[0]-e,world[1]-n],across=Math.abs(q[0]*axle[0]+q[1]*axle[1]),along=Math.abs(q[0]*forward[0]+q[1]*forward[1]);if(across>.33||along>.18)continue;
     const h=base(...world);if(h===null||h===undefined||Math.abs(h-z-gradient[0]*q[0]-gradient[1]*q[1])>.055)continue;
     const core=1-smooth(.16,.23,across),bank=Math.exp(-Math.pow((across-.27)/.033,2)),target=depth*yielding*(1-smooth(.08,.18,along))*(-core+.28*bank),index=y*SIDE+x,old=this.values[index],change=target<0?Math.min(0,target-old)*gain:old>=0?Math.max(0,target-old)*gain:0,next=Math.fround(Math.max(-.07,Math.min(.02,old+Math.max(-.003,Math.min(.003,change)))));
     if(Math.abs(next-old)>1e-6){edit.push([index,old]);this.set(index,next);}
    }
   }
  }
  return edit;
 }
}
// Nearest texture fetches plus explicit bilinear interpolation match CPU sampling.
export const rutGLSL=`uniform sampler2D rutField;
float soilHeight(vec2 p){vec2 q=(p+vec2(25.))/.05;if(any(lessThan(q,vec2(0.)))||any(greaterThan(q,vec2(1000.))))return 0.;vec2 a=min(floor(q),vec2(999.)),f=q-a;return mix(mix(texture2D(rutField,(a+.5)/1001.).r,texture2D(rutField,(a+vec2(1.,0.)+.5)/1001.).r,f.x),mix(texture2D(rutField,(a+vec2(0.,1.)+.5)/1001.).r,texture2D(rutField,(a+vec2(1.,1.)+.5)/1001.).r,f.x),f.y);}
vec3 soilNormal(vec2 p,vec3 n){float dx=(soilHeight(p+vec2(.05,0.))-soilHeight(p-vec2(.05,0.)))/.1;float dy=(soilHeight(p+vec2(0.,.05))-soilHeight(p-vec2(0.,.05)))/.1;return normalize(n-vec3(dx,dy,0.)*max(.05,n.z));}`;
