import fs from 'node:fs';
import assert from 'node:assert/strict';
import {StereoSurface,solveContact} from './web/mars-mobility.js';

const root=new URL('../../datasets/mars_demo/',import.meta.url);
const index=JSON.parse(fs.readFileSync(new URL('stereo_corridor/index.json',root)));
const reports=[];
for(const id of ['Sol0052_S003D2046','Sol0072_S003D2346']){
 const folder=new URL('stereo_corridor/sites/'+id+'/',root);
 if(!fs.existsSync(new URL('manifest.json',folder)))continue;
 const m=JSON.parse(fs.readFileSync(new URL('manifest.json',folder)));
 const bytes=fs.readFileSync(new URL('terrain.mesh',folder));
 const surface=new StereoSurface(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
 const height=(e,n)=>surface.height(e,n),start=m.route.points[0],travel=Array(6).fill(0);
 let pose={east:start.east_m,north:start.north_m,heading:0},contact=solveContact(height,pose,0,travel),distance=0,blocked=false;
 assert.ok(contact,id+' must support a real rover start');
 assert.equal(height(100,100),null);assert.equal(solveContact(height,{east:100,north:100,heading:0},0,travel),null);
 for(let i=0;i<2000;i++){
  const next={...pose,north:pose.north+.02},roll=travel.map(t=>t+.02),c=solveContact(height,next,0,roll,contact);
  if(!c){blocked=true;break;}
  pose=next;contact=c;distance+=.02;travel.splice(0,6,...roll);
  assert.ok(c.residual<=.015);assert.equal(c.contact.length,6);
 }
 assert.ok(blocked,'A straight drive must stop at missing support or a suspension limit');
 assert.ok(distance>0&&distance<40);
 const station=index.sites.find(s=>s.id===id);
 assert.ok(station.route.distance_m>250);
 reports.push({id,mission_distance_m:station.route.distance_m,local_northward_drive_m:distance,stopped_at_missing_support_or_limit:blocked,contact_residual_m:contact.residual});
}
assert.ok(reports.length,'Warm at least one new site through /api/mars-stereo/<registered-id> before verification');
console.log(JSON.stringify({ok:true,sites:reports},null,2));
