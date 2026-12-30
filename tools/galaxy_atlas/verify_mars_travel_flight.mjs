import assert from 'node:assert/strict';
import {flightPose,stepLift} from './web/mars-travel-flight.js';
import {lookAngles,wrapAngle} from './web/mars-view-handoff.js';
for(const bearing of [-Math.PI,-1,0,1,Math.PI]){
 const near=[10,2,-30],anchor=[10,0,-30],distance=20000;
 assert.deepEqual(flightPose(near,anchor,bearing,-.08,0,distance).position,near);
 let height=0;
 for(let i=0;i<=1000;i++){
  const pose=flightPose(near,anchor,bearing,-.08,i/1000,distance);
  assert.ok(pose.position.every(Number.isFinite));
  assert.ok(pose.position[1]>=height);height=pose.position[1];
  assert.ok(Math.abs(wrapAngle(lookAngles(pose.direction).bearing-bearing))<1e-10);
 }
 assert.ok(Math.abs(height-distance)<.001);
 // Reversing the transition follows exactly the same geometry.
 const out=flightPose(near,anchor,bearing,-.08,.4,distance);
 const back=flightPose(near,anchor,bearing,-.08,1-.6,distance);
 assert.deepEqual(out,back);
}
let lift=1;for(let i=0;i<240;i++)lift=stepLift(lift,0,1/60);
assert.ok(lift>.19&&lift<.21,'Descent must remain visible for five seconds');
for(let i=0;i<61;i++)lift=stepLift(lift,0,1/60);assert.equal(lift,0);
console.log('Travel camera: exact endpoints, smooth altitude, retained compass bearing, reversible geometry, five-second descent passed');
