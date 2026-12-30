// Camera-only transition math. The published route cursor is never altered.
export const ease=t=>{t=Math.max(0,Math.min(1,t));return t*t*t*(t*(t*6-15)+10);};
export function stepLift(lift,target,dt){
 // A complete descent takes five seconds. Departure starts before the edge.
 return Math.max(0,Math.min(1,lift+Math.max(-dt/5,Math.min(dt/3,target-lift))));
}
export function flightPose(near,anchor,bearing,elevation,lift,mapDistance){
 const t=ease(lift),pitch=elevation+(-Math.PI/2+.00001-elevation)*t;
 const direction=[Math.sin(bearing)*Math.cos(pitch),Math.sin(pitch),-Math.cos(bearing)*Math.cos(pitch)];
 const distance=8*Math.expm1(Math.log1p(mapDistance/8)*t);
 // Start at the exact saved near pose. Finish directly over the route cursor,
 // with the same compass direction at the top of the map.
 return{direction,position:near.map((v,k)=>v*(1-t)+anchor[k]*t-direction[k]*distance)};
}
