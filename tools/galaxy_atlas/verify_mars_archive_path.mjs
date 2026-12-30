import fs from 'node:fs';
import assert from 'node:assert/strict';
import {RouteTrack} from './web/mars-route-track.js';
import {advanceRecordedJourney} from './web/mars-journey-stops.js';
import {stereoRouteSites,localRoutePose} from './web/mars-stereo-path.js';

const root=new URL('../../datasets/mars_demo/',import.meta.url);
const missions=JSON.parse(fs.readFileSync(new URL('journeys/journeys.json',root))).missions;
const sites=JSON.parse(fs.readFileSync(new URL('stereo_corridor/archive-index.json',root))).sites;
const report=[];
for(const id of ['curiosity','spirit','opportunity']){
 const mission=missions.find(m=>m.id===id),track=new RouteTrack(mission);
 const localSites=stereoRouteSites(sites.filter(s=>s.mission===id),track);assert.ok(localSites.length);
 for(const site of localSites){
  track.select(site.route.segment,site.route.offset_m);
  const pose=track.pose(),local=localRoutePose(site,pose);
  assert.ok(Math.hypot(local.east,local.north)<1,'Exact station is on the recorded route');
  assert.equal(local.heading,pose.heading);
 }
 track.seek(0);let jumps=0,ended=false;
 for(let i=0;i<100000;i++){
  const result=advanceRecordedJourney(track,1,null,false);if(result.skippedGap)jumps++;
  if(result.end){ended=true;break;}assert.equal(result.paused,false);
 }
 assert.ok(ended);assert.ok(Math.abs(track.distance-track.length)<1e-6);
 report.push({mission:id,uninterrupted_route_m:track.length,registered_stereo_sites:localSites.length,labelled_source_gap_jumps:jumps});
}
console.log(JSON.stringify({ok:true,missions:report},null,2));
