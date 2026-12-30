// Offline JPL/IAU sky sampling. All vectors here are east, north, up.
export const AU_KM=149597870.7, MARS_RADIUS_KM=3396.19, SOL_SECONDS=88775.244;
export const radians=Math.PI/180;
const unit=v=>{const n=Math.hypot(...v);return v.map(x=>x/n);};
export function rotate(q,v){
 const [x,y,z,w]=q,[a,b,c]=v;
 const t=[2*(y*c-z*b),2*(z*a-x*c),2*(x*b-y*a)];
 return [a+w*t[0]+y*t[2]-z*t[1],b+w*t[1]+z*t[0]-x*t[2],c+w*t[2]+x*t[1]-y*t[0]];
}
export function slerp(a,b,t){
 a=unit(Array.from(a));b=unit(Array.from(b));
 let dot=a.reduce((s,v,i)=>s+v*b[i],0),sign=dot<0?-1:1;dot=Math.min(1,Math.abs(dot));
 if(dot>.9995)return unit(a.map((v,i)=>v*(1-t)+b[i]*sign*t));
 const angle=Math.acos(dot),s=Math.sin(angle);
 return a.map((v,i)=>(v*Math.sin((1-t)*angle)+b[i]*sign*Math.sin(t*angle))/s);
}
export function basis(lon,lat){
 const l=lon*radians,p=lat*radians;
 return [[-Math.sin(l),Math.cos(l),0],[-Math.sin(p)*Math.cos(l),-Math.sin(p)*Math.sin(l),Math.cos(p)],[Math.cos(p)*Math.cos(l),Math.cos(p)*Math.sin(l),Math.sin(p)]];
}
export function localVector(body,b){return b.map(row=>row.reduce((s,v,i)=>s+v*body[i],0));}
export function altAz(v){return {altitude:Math.asin(Math.max(-1,Math.min(1,v[2])))/radians,azimuth:(Math.atan2(v[0],v[1])/radians+360)%360};}
export class SkyTable{
 constructor(buffer){
  if(buffer.byteLength<32||new TextDecoder().decode(new Uint8Array(buffer,0,8))!=='MARSSKY1')throw Error('Invalid Mars sky header');
  const d=new DataView(buffer);this.start=d.getFloat64(8,true);this.step=d.getFloat64(16,true);this.rows=d.getUint32(24,true);this.cols=d.getUint32(28,true);
  if(this.cols!==10||this.rows<2||this.rows>200000||this.step!==10800||buffer.byteLength!==32+this.rows*this.cols*4)throw Error('Invalid Mars sky size');
  this.data=new Float32Array(buffer,32);this.stop=this.start+(this.rows-1)*this.step;
  if(this.data.some(x=>!Number.isFinite(x)))throw Error('Nonfinite Mars ephemeris');
 }
 sample(unix,lon,lat){
  if(!Number.isFinite(unix)||unix<this.start||unix>this.stop||!Number.isFinite(lon)||!Number.isFinite(lat)||Math.abs(lat)>90)throw Error('Sky clock outside 1997–2030 coverage');
  const f=(unix-this.start)/this.step,i=Math.min(this.rows-2,Math.floor(f)),t=f-i,a=this.data.subarray(i*10,i*10+10),c=this.data.subarray((i+1)*10,(i+2)*10),q=slerp(a.subarray(0,4),c.subarray(0,4),t),b=basis(lon,lat),observer=b[2].map(x=>x*MARS_RADIUS_KM);
  const target=offset=>{
   const j2000=Array.from({length:3},(_,k)=>(a[offset+k]*(1-t)+c[offset+k]*t)*AU_KM),body=rotate(q,j2000).map((v,k)=>v-observer[k]),distance=Math.hypot(...body),enu=unit(localVector(body,b));
   return {enu,distance_km:distance,...altAz(enu)};
  };
  return {q,basis:b,sun:target(4),earth:target(7),unix,lon,lat};
 }
 event(unix,lon,lat,kind,target='sun'){
  // Next geometric upper-limb crossing, or next solar altitude extremum.
  const end=Math.min(this.stop,unix+SOL_SECONDS*1.12),alt=t=>{const s=this.sample(t,lon,lat)[target];return s.altitude+(target==='sun'?Math.asin(695700/s.distance_km)/radians:0);};
  if(kind==='day'||kind==='night'){
   let best=unix,bestAlt=alt(unix),sign=kind==='day'?1:-1;
   for(let t=unix+300;t<=end;t+=300){const v=alt(t);if(sign*v>sign*bestAlt){best=t;bestAlt=v;}}
   let lo=Math.max(unix,best-300),hi=Math.min(end,best+300);
   for(let j=0;j<20;j++){const a=lo+(hi-lo)/3,b=hi-(hi-lo)/3;if(sign*alt(a)>sign*alt(b))hi=b;else lo=a;}
   return (lo+hi)/2;
  }
  let prev=alt(unix);
  for(let t=unix+600;t<=end;t+=600){const v=alt(t),cross=kind==='sunrise'?prev<=0&&v>0:prev>=0&&v<0;if(cross){let lo=t-600,hi=t;for(let j=0;j<20;j++){const mid=(lo+hi)/2;if((alt(mid)>0)===(kind==='sunrise'))hi=mid;else lo=mid;}return(lo+hi)/2;}prev=v;}
  return null; // No event at polar sites: never invent one.
 }
}
