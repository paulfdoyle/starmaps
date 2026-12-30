import * as THREE from 'three';
export const FLIGHT_MS=2500;
export const RETURN_FLIGHT_MS=4500;
export function cameraPose(camera,target) {
  const distance=camera.position.distanceTo(target);
  return {target:target.clone(),quaternion:camera.quaternion.clone(),distance,
    span:camera.isOrthographicCamera?(camera.top-camera.bottom)/2/camera.zoom:distance*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))/camera.zoom,
    perspective:camera.isOrthographicCamera?0:1,near:camera.near,far:camera.far};
}
export function blendPose(from,to,anchor,time) {
  if(time<=0)return from;if(time>=1)return to;
  const t=time*time*time*(10+time*(-15+6*time)),logMix=(a,b)=>Math.exp(Math.log(a)*(1-t)+Math.log(b)*t),span=logMix(from.span,to.span);
  const target=from.target.clone().sub(anchor).multiplyScalar((1-t)/from.span).addScaledVector(to.target.clone().sub(anchor),t/to.span).multiplyScalar(span).add(anchor);
  return {target,quaternion:from.quaternion.clone().slerp(to.quaternion,t),span,distance:logMix(from.distance,to.distance),perspective:from.perspective*(1-t)+to.perspective*t,near:logMix(from.near,to.near),far:logMix(from.far,to.far)};
}
export function applyPose(camera,pose,aspect) {
  camera.quaternion.copy(pose.quaternion);camera.up.set(0,1,0).applyQuaternion(pose.quaternion);
  camera.position.set(0,0,pose.distance).applyQuaternion(pose.quaternion).add(pose.target);
  const p=pose.perspective,d=pose.distance,n=pose.near,f=pose.far,wn=1-p+p*n/d,wf=1-p+p*f/d,a=-(wf+wn)/(f-n),b=-wn+a*n;
  camera.projectionMatrix.set(1/(pose.span*aspect),0,0,0, 0,1/pose.span,0,0, 0,0,a,b, 0,0,-p/d,1-p);
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();camera.updateMatrixWorld();
}
