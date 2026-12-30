import fs from 'node:fs';
import assert from 'node:assert/strict';
import {RouteTrack} from './web/mars-route-track.js';
import {StereoSurface,solveContact} from './web/mars-mobility.js';
import {stereoRouteSites,stereoCandidate,localRoutePose,maskClearance,coverageBlend} from './web/mars-stereo-path.js';
import {PhotoStops} from './web/mars-photo-stops.js';
import {advanceRecordedJourney} from './web/mars-journey-stops.js';

const root=new URL('../../datasets/mars_demo/',import.meta.url),mission=JSON.parse(fs.readFileSync(new URL('journeys/journeys.json',root))).missions[0];
const rawSites=JSON.parse(fs.readFileSync(new URL('stereo_corridor/index.json',root))).sites;
const track=new RouteTrack(mission),sites=stereoRouteSites(rawSites,track),reports=[];
for(const site of sites.slice(0,3)){
 const folder=new URL(site.id===sites[0].id?'stereo/':'stereo_corridor/sites/'+site.id+'/',root);
 if(!fs.existsSync(new URL('terrain.mesh',folder)))continue;
 const raw=fs.readFileSync(new URL('terrain.mesh',folder)),surface=new StereoSurface(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength));
 const m=JSON.parse(fs.readFileSync(new URL('manifest.json',folder))),field=maskClearance(new Uint8Array(fs.readFileSync(new URL('coverage.u8',folder))),...m.grid_shape);
 let measured=0,visible=0,unknown=0;
 for(let d=Math.max(0,site.cursor_distance_m-20);d<site.cursor_distance_m+20;d+=.5){
  track.seek(d);const p=track.pose(),local=localRoutePose(site,p);
  assert.ok(Math.abs(site.origin[0]+local.east-p.east)<1e-8);assert.ok(Math.abs(site.origin[1]+local.north-p.north)<1e-8);assert.equal(local.heading,p.heading);
  const c=solveContact((e,n)=>surface.height(e,n),local,0,Array(6).fill(0));
  if(c){measured++;if(coverageBlend(field,m.grid_shape,c.contact)>.05)visible++;assert.equal(c.contact.length,6);}else unknown++;
 }
 assert.ok(measured>10&&visible>5);
 // Optional corridor sites can be evicted. The permanent landing mesh may
 // cover every sampled route pose, but its unobserved corners must stay empty.
 assert.equal(surface.height(24,24),null);
 assert.equal(solveContact((e,n)=>surface.height(e,n),{east:24,north:24,heading:0},0,Array(6).fill(0)),null);
 reports.push({id:site.id,measured,visible,unsupported:unknown,unobserved_ground_rejected:true});
}
assert.ok(reports.length);
if(reports.some(r=>r.id!==sites[0].id))assert.ok(reports.some(r=>r.unsupported>0),'Cached corridor stations retain their measured support gaps');
let gaps=0,steps=0;track.seek(0);
while(++steps<10000){const result=advanceRecordedJourney(track,1000,null);if(result.end)break;assert.equal(result.paused,false);assert.equal(track.pending,null);if(result.skippedGap){gaps++;assert.ok(result.skippedGap.metres>5);}}
assert.ok(track.distance===track.length);assert.equal(gaps,8);
track.seek(0);const photos=new PhotoStops([{id:'opt-in-photo',route:{segment:0,offset_m:0}}],track);assert.ok(advanceRecordedJourney(track,10,photos).stop);
const gapIndex=track.segments.findIndex(s=>s.gap_before_m>5);track.select(gapIndex-1,track.segments[gapIndex-1].length);assert.ok(advanceRecordedJourney(track,10,null,true).gap);assert.equal(track.pending,gapIndex);
const synthetic=new RouteTrack({route_available:true,context:{bounds_lon_lat:[0,0,.001,.001]},segments:[{coordinates:[[0,0],[.00001,0]],gap_before_m:0},{coordinates:[[0,0],[.00001,0]],gap_before_m:10}]});
const index=stereoRouteSites([{id:'before',lon_lat:[0,0],source_radius_m:20,route:{segment:0,offset_m:0}}],synthetic);synthetic.select(1);assert.equal(stereoCandidate(index,synthetic),null,'Nearby geography cannot join opposite sides of a source gap');
const mask=new Uint8Array(121).fill(1);mask[60]=0;const field=maskClearance(mask,11,11);assert.equal(field[60],0);assert.ok(Math.abs(field[59]-.1)<1e-7);assert.equal(coverageBlend(field,[11,11],[[100,100,0]]),0);
console.log(JSON.stringify({ok:true,sites:reports,uninterrupted_route_m:track.length,explicitly_skipped_source_gaps:gaps,photo_and_gap_pauses_opt_in:true},null,2));
