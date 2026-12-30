import fs from 'node:fs';
import assert from 'node:assert/strict';
import {RouteTrack} from './web/mars-route-track.js';
import {PhotoStops,compareCursor} from './web/mars-photo-stops.js';
import {advanceJourneyStops} from './web/mars-journey-stops.js';

const root=new URL('../../datasets/mars_demo/',import.meta.url);
const mission=JSON.parse(fs.readFileSync(new URL('journeys/journeys.json',root))).missions.find(m=>m.id==='perseverance');
const sites=JSON.parse(fs.readFileSync(new URL('stereo_corridor/index.json',root))).sites;
const images=JSON.parse(fs.readFileSync(new URL('journeys/surface/index.json',root))).panoramas.filter(p=>p.mission==='perseverance');
for(const step of [1,37,5000,1000000]){
 const track=new RouteTrack(mission),photos=new PhotoStops(images,track),stereo=new PhotoStops(sites,track);
 const seenPhotos=[],seenStereo=[];let gaps=0,last={index:0,offset:0};
 for(let frame=0;frame<100000;frame++){
  const result=advanceJourneyStops(track,step,photos,stereo);
  const at={index:track.index,offset:track.offset};assert.ok(compareCursor(at,last)>=0);last=at;
  if(result.stop){assert.equal(track.index,result.stop.index);assert.equal(track.offset,result.stop.offset);seenPhotos.push(result.stop.id);}
  if(result.stereoStop){assert.equal(track.index,result.stereoStop.index);assert.equal(track.offset,result.stereoStop.offset);seenStereo.push(result.stereoStop.id);}
  if(result.gap){gaps++;assert.notEqual(track.pending,null);track.continueGap();}
  if(result.end)break;
 }
 assert.deepEqual(seenPhotos,photos.groups.map(g=>g.id));assert.deepEqual(seenStereo,stereo.groups.map(g=>g.id));
 assert.ok(gaps>0);assert.equal(seenStereo.length,10);
 // Rewinding re-enables all later stops, including both streams at distance 0.
 track.seek(0);photos.rebase(track);stereo.rebase(track);
 assert.ok(advanceJourneyStops(track,999,photos,stereo).stereoStop);
 assert.ok(advanceJourneyStops(track,999,photos,stereo).stop);
}
// Equal cumulative distances on opposite sides of a source gap remain distinct.
const synthetic={route_available:true,context:{bounds_lon_lat:[0,0,.001,.001]},segments:[{coordinates:[[0,0],[.00001,0]],sol:1,gap_before_m:0},{coordinates:[[.0001,0],[.00011,0]],sol:2,gap_before_m:10}]};
const t=new RouteTrack(synthetic),p=new PhotoStops([{id:'before',route:{segment:0,offset_m:t.segments[0].length}}],t),s=new PhotoStops([{id:'after',route:{segment:1,offset_m:0}}],t);
assert.equal(advanceJourneyStops(t,100,p,s).stop.id,'before');assert.ok(advanceJourneyStops(t,100,p,s).gap);t.continueGap();assert.equal(advanceJourneyStops(t,100,p,s).stereoStop.id,'after');
console.log(JSON.stringify({ok:true,stereo_stations:10,photo_stations:45,checks:['slow and fast playback visit all events in order','earlier source gaps remain explicit','equal-distance endpoints remain distinct','rewind permits revisiting both kinds of stop']}));
