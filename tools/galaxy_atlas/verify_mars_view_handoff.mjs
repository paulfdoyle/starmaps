import assert from 'node:assert/strict';
import {lookAngles,stereoViewFromLook,routeViewFromLook,wrapAngle,smoothHandoff} from './web/mars-view-handoff.js';
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-10,`${a} != ${b}`);
for(const heading of [-Math.PI,-2,-.01,0,1,Math.PI,10])for(const bearing of [-Math.PI,-1,0,2,Math.PI])for(const elevation of [-1.4,-.3,0,.8]){
 const direction=[Math.sin(bearing)*Math.cos(elevation),Math.sin(elevation),-Math.cos(bearing)*Math.cos(elevation)],look=lookAngles(direction);
 near(wrapAngle(look.bearing-bearing),0);near(look.elevation,elevation);
 const mast=stereoViewFromLook({...look,mode:'surface',distance:1,fov:63},heading);
 near(wrapAngle(heading+mast.yaw-bearing),0);near(mast.mastPitch,elevation);assert.equal(mast.fov,63);
 const route=routeViewFromLook({...look,mast:true,distance:1,fov:63},heading);
 near(wrapAngle(heading+route.yaw-bearing),0);near(route.pitch,elevation);
 if(elevation<0){const orbit=stereoViewFromLook({...look,mode:'follow',distance:25,fov:52},heading);near(wrapAngle(heading+orbit.yaw-bearing),0);near(-orbit.pitch,elevation);const back=routeViewFromLook({...look,mast:false,distance:25,fov:52},heading);near(wrapAngle(-back.yaw-bearing),0);near(-back.pitch,elevation);assert.equal(back.cameraDistance,25);}
}
near(smoothHandoff(0),0);near(smoothHandoff(1),1);assert.ok(smoothHandoff(.0001)<1e-10);assert.ok(1-smoothHandoff(.9999)<1e-10);near(smoothHandoff(.5),.5);
near(Math.abs(wrapAngle((179-(-179))*Math.PI/180)),2*Math.PI/180);
console.log(JSON.stringify({ok:true,checks:['global orbit and rover-relative camera conventions agree','rover-eye pitch, bearing and field of view round-trip','all compass quadrants and heading wrap are covered','approach and return easing have zero endpoint velocity and acceleration']}));
