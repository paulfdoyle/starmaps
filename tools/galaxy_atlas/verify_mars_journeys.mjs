import assert from 'node:assert/strict';
import fs from 'node:fs';
import {SkyTable,radians} from './web/mars-sky-math.js';
import {RouteTrack} from './web/mars-route-track.js';
const root=new URL('../../datasets/mars_demo/journeys/',import.meta.url),read=name=>fs.readFileSync(new URL(name,root));
const manifest=JSON.parse(read('sky.json')),b=read('sky.bin'),sky=new SkyTable(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));
let maxError=0;
for(const c of manifest.validation.checks){const sample=sky.sample(Date.parse(c.utc+'Z')/1000,c.lon,c.lat),v=sample[c.target.toLowerCase()].enu,dot=v.reduce((s,x,i)=>s+x*c.expected_enu[i],0),error=Math.acos(Math.max(-1,Math.min(1,dot)))/radians*3600;maxError=Math.max(maxError,error);assert.ok(error<.2,JSON.stringify({c,error}));}
const start=Date.parse('2021-03-05T05:23:17Z')/1000;
for(const [lon,lat]of[[77.45,18.44],[137.44,-4.59],[175.48,-14.57],[-5.53,-1.95]])for(const kind of ['sunrise','sunset','day','night']){
 const t=sky.event(start,lon,lat,kind);assert.ok(t>=start&&t<=start+100000);const sun=sky.sample(t,lon,lat).sun;
 if(['sunrise','sunset'].includes(kind)){assert.ok(Math.abs(sun.altitude+Math.asin(695700/sun.distance_km)/radians)<.00001);const a=sky.sample(t-1,lon,lat).sun.altitude,c=sky.sample(t+1,lon,lat).sun.altitude;assert.equal(c>a,kind==='sunrise');}else assert.ok(kind==='day'?sun.altitude>40:sun.altitude< -40);
}
assert.throws(()=>sky.sample(sky.start-1,0,0));assert.throws(()=>new SkyTable(new ArrayBuffer(32)));
const journeys=JSON.parse(read('journeys.json')),routes=[];
for(const m of journeys.missions.filter(m=>m.route_available)){
 const track=new RouteTrack(m);assert.ok(Math.abs(track.length-m.length_m)/m.length_m<.001);assert.equal(track.segments.length,m.segments.length);let expectedGaps=m.segments.filter(s=>s.gap_before_m>5).length,foundGaps=0;
 while(track.distance<track.length){const result=track.advance(track.length*2);if(result.gap){foundGaps++;assert.equal(track.offset,track.segments[track.index].length);const distance=track.distance;track.advance(1000);assert.equal(track.distance,distance);track.continueGap();}else break;}
 assert.equal(foundGaps,expectedGaps);assert.ok(Math.abs(track.distance-track.length)<1e-6);track.seek(track.length*.5);const p=track.pose();assert.ok(p.lonLat.every(Number.isFinite));const q=track.project(p.lonLat);assert.ok(Math.hypot(q[0]-p.east,q[1]-p.north)<1e-5);track.select(0);assert.equal(track.distance,0);routes.push({id:m.id,km:track.length/1000,parts:track.segments.length,explicitGaps:foundGaps});
}
console.log(JSON.stringify({ok:true,max_spice_error_arcsec:maxError,sky_events:16,routes},null,2));
