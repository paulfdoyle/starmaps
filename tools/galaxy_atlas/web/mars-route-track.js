// Published line parts remain separate: no invented road across source gaps.
const R=3396190,rad=Math.PI/180;
export class RouteTrack{
 constructor(mission){
  if(!mission.route_available||!mission.segments?.length||mission.segments.length>50000)throw Error('No imported route');
  this.mission=mission;const b=mission.context.bounds_lon_lat;this.lon0=(b[0]+b[2])/2;this.lat0=(b[1]+b[3])/2;this.scale=R*rad;this.eastScale=this.scale*Math.cos(this.lat0*rad);this.length=0;
  this.segments=mission.segments.map((s,index)=>{
   if(s.coordinates.length<2||s.coordinates.length>100000)throw Error('Invalid route part');const points=s.coordinates.map(p=>{if(!p.slice(0,2).every(Number.isFinite)||Math.abs(p[0])>360||Math.abs(p[1])>90)throw Error('Invalid route coordinate');return this.project(p);}),cumulative=[0];
   for(let i=1;i<points.length;i++)cumulative.push(cumulative.at(-1)+Math.hypot(points[i][0]-points[i-1][0],points[i][1]-points[i-1][1]));
   const out={...s,index,points,cumulative,start:this.length,length:cumulative.at(-1)};if(out.length<=0)throw Error('Zero-length route part');this.length+=out.length;return out;
  });this.index=0;this.offset=0;this.pending=null;
 }
 project(p){return [(p[0]-this.lon0)*this.eastScale,(p[1]-this.lat0)*this.scale];}
 geographic(e,n){return [e/this.eastScale+this.lon0,n/this.scale+this.lat0];}
 select(index,offset=0){this.index=Math.max(0,Math.min(this.segments.length-1,index));this.offset=Math.max(0,Math.min(this.segments[this.index].length,offset));this.pending=null;return this.pose();}
 seek(distance){const d=Math.max(0,Math.min(this.length,distance));let lo=0,hi=this.segments.length-1;while(lo<hi){const mid=(lo+hi)>>1;if(this.segments[mid].start+this.segments[mid].length<d)lo=mid+1;else hi=mid;}return this.select(lo,d-this.segments[lo].start);}
 get distance(){return this.segments[this.index].start+this.offset;}
 pose(){const s=this.segments[this.index],d=this.offset;let lo=0,hi=s.points.length-2;while(lo<hi){const mid=(lo+hi)>>1;if(s.cumulative[mid+1]<d)lo=mid+1;else hi=mid;}const a=s.points[lo],b=s.points[lo+1],t=(d-s.cumulative[lo])/(s.cumulative[lo+1]-s.cumulative[lo]),east=a[0]+(b[0]-a[0])*t,north=a[1]+(b[1]-a[1])*t;return {east,north,heading:Math.atan2(b[0]-a[0],b[1]-a[1]),lonLat:this.geographic(east,north),sol:s.sol,endSol:s.end_sol,segment:this.index};}
 advance(metres){
  if(this.pending!==null)return {paused:true,gap:this.segments[this.pending].gap_before_m};let remaining=Math.max(0,metres);
  while(remaining>0){const s=this.segments[this.index],available=s.length-this.offset;if(remaining<=available){this.offset+=remaining;return {paused:false};}remaining-=available;this.offset=s.length;if(this.index===this.segments.length-1)return{paused:true,end:true};const next=this.segments[this.index+1];if(next.gap_before_m>5){this.pending=this.index+1;return{paused:true,gap:next.gap_before_m};}this.index++;this.offset=0;}
  return{paused:false};
 }
 continueGap(){if(this.pending!==null)this.select(this.pending);}
}
