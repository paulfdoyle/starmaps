// Both renderers use east/up/south coordinates. Keep compass bearings explicit:
// the route orbit's yaw is global and negated; the lab yaw is rover-relative.
export const wrapAngle=a=>Math.atan2(Math.sin(a),Math.cos(a));
export const smoothHandoff=t=>{t=Math.max(0,Math.min(1,t));return t*t*t*(t*(t*6-15)+10);};
export function lookAngles(direction){
  const length=Math.hypot(...direction);
  if(!(length>0))throw Error('Invalid camera direction');
  return{bearing:Math.atan2(direction[0],-direction[2]),elevation:Math.asin(Math.max(-1,Math.min(1,direction[1]/length)))};
}
export function stereoViewFromLook(view,heading){
  return{mast:view.mode==='surface',yaw:wrapAngle(view.bearing-heading),pitch:Math.max(.001,Math.min(1.56,-view.elevation)),mastPitch:view.elevation,cameraDistance:view.distance,fov:view.fov};
}
export function routeViewFromLook(view,heading){
  return view.mast?{mode:'surface',yaw:wrapAngle(view.bearing-heading),pitch:view.elevation,cameraDistance:25,fov:view.fov}:{mode:'follow',yaw:wrapAngle(-view.bearing),pitch:-view.elevation,cameraDistance:view.distance,fov:view.fov};
}
