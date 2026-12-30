import assert from 'node:assert/strict';
import fs from 'node:fs';
import {RouteTrack} from './web/mars-route-track.js';
import {PhotoStops} from './web/mars-photo-stops.js';
const metre=180/(Math.PI*3396190),coordinate=x=>[x*metre,0,null];
const mission={route_available:true,context:{bounds_lon_lat:[-.01,-.01,.01,.01]},segments:[
 {coordinates:[coordinate(0),coordinate(10)],gap_before_m:0},
 {coordinates:[coordinate(10),coordinate(20)],gap_before_m:0},
 {coordinates:[coordinate(100),coordinate(110)],gap_before_m:80}
]};
const photo=(id,segment,offset_m)=>({id,route:{segment,offset_m}});
const checks=[];
{
 const t=new RouteTrack(mission),plan=new PhotoStops([photo('first',0,5),photo('second',1,2),photo('same-location',1,2.5),photo('far-side',2,0)],t);
 assert.equal(plan.groups.length,3);assert.equal(plan.advance(t,1000).stop.id,'first');assert.equal(t.index,0);assert.equal(t.offset,5);assert.equal(t.pending,null);
 assert.equal(plan.advance(t,1000).stop.id,'second');assert.equal(t.index,1);assert.equal(t.offset,2);assert.equal(plan.groups[1].photos.length,2);
 let result=plan.advance(t,1000);assert.equal(result.gap,80);assert.equal(t.index,1);assert.equal(t.pending,2);assert.equal(plan.advance(t,1000).gap,80);
 t.continueGap();result=plan.advance(t,0);assert.equal(result.stop.id,'far-side');assert.equal(t.index,2);assert.equal(t.offset,0);assert.ok(plan.advance(t,1000).end);
 checks.push('Fast frames clamp to the first photo; co-located photos share a stop; gap endpoints with equal route distance stay distinct');
}
{
 const t=new RouteTrack(mission),plan=new PhotoStops([photo('landing',0,0)],t);
 assert.equal(plan.advance(t,1).stop.id,'landing');assert.equal(t.distance,0);assert.equal(plan.advance(t,1).stop,undefined);assert.equal(t.distance,1);
 t.seek(0);plan.rebase(t);assert.equal(plan.advance(t,1).stop.id,'landing');t.seek(0);plan.rebase(t);plan.markPhoto(0);assert.equal(plan.advance(t,1).stop,undefined);
 checks.push('Landing photos stop once, explicit rewind permits revisiting, and manually viewed photos do not immediately reopen');
}
assert.throws(()=>new PhotoStops([photo('invalid',50,0)],new RouteTrack(mission)));
const root=new URL('../../datasets/mars_demo/journeys/',import.meta.url),read=n=>JSON.parse(fs.readFileSync(new URL(n,root))),journeys=read('journeys.json'),photos=read('surface/index.json').panoramas,routes=[];
for(const m of journeys.missions.filter(m=>m.route_available)){
 const t=new RouteTrack(m),p=photos.filter(p=>p.mission===m.id).sort((a,b)=>a.route.distance_m-b.route.distance_m),plan=new PhotoStops(p,t),seen=new Set();let gaps=0;
 for(let i=0;i<plan.groups.length+50;i++){
  const result=plan.advance(t,t.length*2);
  if(result.stop){assert.ok(!seen.has(result.stop.id));seen.add(result.stop.id);assert.equal(t.index,result.stop.index);assert.equal(t.offset,result.stop.offset);}
  else if(result.gap){gaps++;assert.equal(t.offset,t.segments[t.index].length);t.continueGap();}
  else if(result.end)break;
 }
 assert.equal(seen.size,plan.groups.length);assert.equal(gaps,t.segments.filter(s=>s.gap_before_m>5).length);assert.ok(Math.abs(t.distance-t.length)<1e-6);routes.push({id:m.id,photos:p.length,stops:plan.groups.length,gaps});
}
console.log(JSON.stringify({ok:true,checks,routes},null,2));
