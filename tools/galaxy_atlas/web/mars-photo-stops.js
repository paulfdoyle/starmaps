// Photo arrivals are ordered by source line/offset, including across route gaps.
// Derived route distance alone cannot distinguish the two ends of a source gap.
const EPS=1e-7;
export function compareCursor(a,b){return a.index-b.index||((Math.abs(a.offset-b.offset)<=EPS)?0:a.offset-b.offset);}
const cursor=track=>({index:track.index,offset:track.offset});
export class PhotoStops{
 constructor(photos,track){
  this.visited=new Set();this.groups=[];this.photoGroup=new Map();
  const gaps=[];let count=0;for(const s of track.segments){if(s.gap_before_m>5)count++;gaps.push(count);}
  const entries=photos.map((p,photo)=>{const index=p.route.segment,s=track.segments[index];if(!s||!Number.isFinite(p.route.offset_m))throw Error('Invalid panorama route station');const offset=Math.max(0,Math.min(s.length,p.route.offset_m));let i=0;while(i<s.points.length-2&&s.cumulative[i+1]<offset)i++;const a=s.points[i],b=s.points[i+1],f=(offset-s.cumulative[i])/(s.cumulative[i+1]-s.cumulative[i]),point=a.map((v,k)=>v+(b[k]-v)*f);return{index,offset,photo,id:p.id,distance:s.start+offset,point};}).sort(compareCursor);
  for(const entry of entries){
   let group=this.groups.at(-1);
   // Nearby photographs share a stop only within the same continuous source
   // section. Never merge opposite sides of a gap with equal driven distance.
   if(!group||entry.distance-group.distance>1||Math.hypot(entry.point[0]-group.point[0],entry.point[1]-group.point[1])>1||gaps[entry.index]!==gaps[group.index]){
    group={id:entry.id,index:entry.index,offset:entry.offset,distance:entry.distance,point:entry.point,photos:[]};this.groups.push(group);
   }
   group.photos.push(entry.photo);this.photoGroup.set(entry.photo,group);
  }
 }
 next(track){const at=cursor(track);return this.groups.find(g=>!this.visited.has(g.id)&&compareCursor(g,at)>=0)||null;}
 markPhoto(index){const g=this.photoGroup.get(index);if(g)this.visited.add(g.id);}
 rebase(track){const at=cursor(track);for(const g of this.groups)if(compareCursor(g,at)>=0)this.visited.delete(g.id);}
 advance(track,metres){
  const next=this.next(track);if(next&&compareCursor(next,cursor(track))===0){this.visited.add(next.id);return{paused:true,stop:next};}
  const result=track.advance(metres);
  if(next&&compareCursor(cursor(track),next)>=0){
   // RouteTrack can stop at an earlier gap, in which case this branch cannot
   // fire. If a frame crossed the photo first, clamp to that exact source
   // station and leave the later gap to be encountered after continuing.
   track.select(next.index,next.offset);this.visited.add(next.id);return{paused:true,stop:next};
  }
  return result;
 }
}
